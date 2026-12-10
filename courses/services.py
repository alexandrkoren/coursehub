"""Сервисы приложения courses: права доступа и операции над лекциями."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.storage import default_storage
from django.db import transaction
from django.db.models import Count

from accounts.models import User

from . import ai
from .models import (
    QUIZ_OPTION_COUNT,
    Course,
    CourseEnrollment,
    Lecture,
    Quiz,
    QuizAttempt,
    QuizVariant,
)


class QuizGenerationError(ValueError):
    """Контрольную работу нельзя сгенерировать (нет студентов, есть попытки)."""


class QuizUnavailableError(ValueError):
    """Работа недоступна студенту: варианты ещё не сгенерированы."""


def can_manage_course(user, course: Course | None = None) -> bool:
    """Управлять курсами может только администратор.

    Параметр course принимается для единообразного вызова из объектных проверок
    и намеренно не влияет на результат: отдельных правил для конкретного курса нет.
    """
    return user.is_authenticated and user.is_admin


def can_manage_lectures(user, course: Course) -> bool:
    """Лекции ведёт администратор или преподаватель, закреплённый за курсом.

    Если у курса нет преподавателя, добавлять лекции может только администратор.
    """
    if not user.is_authenticated:
        return False
    if user.is_admin:
        return True
    return user.role == User.Role.TEACHER and course.teacher_id == user.pk


def can_view_course(user, course: Course | None = None) -> bool:
    """Курс и его лекции доступны любому аутентифицированному пользователю."""
    return user.is_authenticated


def can_enroll(user) -> bool:
    """Записываться на курсы может только пользователь с ролью студента."""
    return user.is_authenticated and user.role == User.Role.STUDENT


def is_enrolled(user, course: Course) -> bool:
    """Проверяет, записан ли пользователь на курс."""
    if not can_enroll(user):
        return False
    return CourseEnrollment.objects.filter(course=course, student=user).exists()


def create_lecture(
    user,
    course: Course,
    *,
    title: str,
    content: str,
    order: int = 0,
    document=None,
) -> Lecture:
    """Создаёт лекцию курса от имени пользователя с проверкой прав.

    Документ необязателен: пустое значение сохраняется как `''`, а не `NULL`.
    """
    _ensure_can_manage_lectures(user, course)
    return Lecture.objects.create(
        course=course,
        title=title,
        content=content,
        order=order,
        document=document or '',
    )


def update_lecture(
    user,
    lecture: Lecture,
    *,
    title: str,
    content: str,
    order: int = 0,
    document=None,
    remove_document: bool = False,
) -> Lecture:
    """Обновляет лекцию, проверяя права пользователя на её курс.

    Решение о документе принимает сервис: `remove_document=True` очищает его,
    заданный `document` заменяет прежний файл, а пустое значение означает
    «не трогать». Имя прежнего файла читается из базы: `ModelForm` перезаписывает
    поле документа прямо в объекте ещё до вызова этого сервиса, поэтому в памяти
    оно может быть уже новым. Заменённый или удалённый файл стирается с диска.
    Файлы, удалённые через `/admin/` или каскадом вместе с курсом, на диске
    остаются — это известное ограничение, такой мусор удаляют вручную.
    """
    _ensure_can_manage_lectures(user, lecture.course)
    stored_document = (
        Lecture.objects.filter(pk=lecture.pk)
        .values_list('document', flat=True)
        .first()
        or ''
    )
    if remove_document:
        lecture.document = ''
    elif document:
        lecture.document = document

    lecture.title = title
    lecture.content = content
    lecture.order = order
    lecture.save()

    if stored_document and (remove_document or document):
        _delete_document_file(stored_document)
    return lecture


def delete_lecture(user, lecture: Lecture) -> None:
    """Удаляет лекцию, проверяя права пользователя на её курс.

    Вместе с лекцией с диска удаляется её документ. Каскадное удаление лекций
    (например, при удалении курса) файлы не чистит — это известное ограничение.
    """
    _ensure_can_manage_lectures(user, lecture.course)
    document_name = lecture.document.name
    lecture.delete()
    _delete_document_file(document_name)


def enroll_student(user, course: Course) -> CourseEnrollment:
    """Записывает студента на курс; повторный вызов дубль не создаёт."""
    _ensure_can_enroll(user)
    enrollment, _ = CourseEnrollment.objects.get_or_create(
        course=course,
        student=user,
    )
    return enrollment


def unenroll_student(user, course: Course) -> None:
    """Отписывает студента от курса; отсутствие записи ошибкой не считается."""
    _ensure_can_enroll(user)
    CourseEnrollment.objects.filter(course=course, student=user).delete()


def _ensure_can_enroll(user) -> None:
    """Прерывает операцию, если пользователь не вправе записываться на курсы."""
    if not can_enroll(user):
        raise PermissionDenied('Записываться на курсы может только студент.')


def create_quiz(
    user,
    course: Course,
    *,
    title: str,
    question_count: int,
    lectures,
) -> Quiz:
    """Создаёт контрольную работу курса с проверкой прав.

    Работа может опираться только на лекции своего курса.
    """
    _ensure_can_manage_lectures(user, course)
    lecture_list = list(lectures)
    if not lecture_list:
        raise ValidationError('Выберите хотя бы одну лекцию.')
    if any(lecture.course_id != course.pk for lecture in lecture_list):
        raise ValidationError('Все лекции должны принадлежать этому курсу.')
    quiz = Quiz.objects.create(
        course=course,
        title=title,
        question_count=question_count,
    )
    quiz.lectures.set(lecture_list)
    return quiz


def delete_quiz(user, quiz: Quiz) -> None:
    """Удаляет работу вместе с вариантами и попытками."""
    _ensure_can_manage_lectures(user, quiz.course)
    quiz.delete()


def build_quiz_material(quiz: Quiz) -> str:
    """Собирает материал лекций для генерации работы.

    В материал попадают содержимое лекций и текст приложенных документов
    поддерживаемых форматов; PDF пропускается, поскольку разобрать его без
    отдельной библиотеки нельзя.
    """
    parts: list[str] = []
    for lecture in quiz.lectures.all():
        parts.append(f'Лекция: {lecture.title}\n{lecture.content}')
        document_name = lecture.document.name
        if document_name and ai.is_text_document_supported(document_name):
            document = lecture.document.open('rb')
            try:
                parts.append(ai.extract_document_text(document, document_name))
            finally:
                document.close()
    return '\n\n'.join(parts)[:ai.AI_MAX_INPUT_CHARS]


def generate_quiz_variants(user, quiz: Quiz) -> int:
    """Создаёт варианты работы: их столько, сколько студентов записано на курс.

    Прежние варианты заменяются, но только пока работу никто не проходил:
    иначе генерация запрещена, чтобы не потерять попытки студентов.
    """
    _ensure_can_manage_lectures(user, quiz.course)
    if quiz.attempts.exists():
        raise QuizGenerationError('Работу уже проходили: перегенерация запрещена.')
    variants_count = quiz.course.students.count()
    if not variants_count:
        raise QuizGenerationError('На курс ещё не записан ни один студент.')
    questions_by_variant = ai.generate_quiz_variants(
        build_quiz_material(quiz),
        quiz.question_count,
        variants_count,
    )
    with transaction.atomic():
        quiz.variants.all().delete()
        for number, questions in enumerate(questions_by_variant, start=1):
            QuizVariant.objects.create(
                quiz=quiz,
                number=number,
                questions=questions,
            )
    return len(questions_by_variant)


def take_quiz(user, quiz: Quiz, answers) -> QuizAttempt:
    """Проходит работу от имени студента: попытка создаётся ровно одна.

    Повторный вызов возвращает уже сохранённую попытку, не перезаписывая
    ответы и баллы.
    """
    if not is_enrolled(user, quiz.course):
        raise PermissionDenied('Пройти работу может только записанный студент.')
    existing = QuizAttempt.objects.filter(quiz=quiz, student=user).first()
    if existing is not None:
        return existing
    variant = pick_quiz_variant(quiz)
    if variant is None:
        raise QuizUnavailableError('Варианты работы ещё не сгенерированы.')
    questions = variant.questions
    option_indexes = _quiz_answers(answers, len(questions))
    score = sum(
        1
        for question, answer in zip(questions, option_indexes)
        if question['correct'] == answer
    )
    attempt, _ = QuizAttempt.objects.get_or_create(
        quiz=quiz,
        student=user,
        defaults={
            'variant': variant,
            'answers': option_indexes,
            'score': score,
            'max_score': len(questions),
        },
    )
    return attempt


def _quiz_answers(answers, question_count: int) -> list[int]:
    """Приводит ответы студента к списку индексов выбранных вариантов."""
    if not isinstance(answers, (list, tuple)) or len(answers) != question_count:
        raise ValidationError('Ответьте на все вопросы работы.')
    indexes: list[int] = []
    for answer in answers:
        if isinstance(answer, bool) or not isinstance(answer, int):
            raise ValidationError('Ответы должны быть номерами вариантов.')
        if not 0 <= answer < QUIZ_OPTION_COUNT:
            raise ValidationError('Выбран несуществующий вариант ответа.')
        indexes.append(answer)
    return indexes


def pick_quiz_variant(quiz: Quiz) -> QuizVariant | None:
    """Выбирает наименее использованный вариант, затем вариант с меньшим номером.

    Выбор детерминированный, поэтому страница прохождения и проверка ответов
    работают с одним и тем же вариантом.
    """
    return (
        quiz.variants.annotate(attempts_count=Count('attempts'))
        .order_by('attempts_count', 'number')
        .first()
    )


def _delete_document_file(storage_name: str) -> None:
    """Удаляет файл документа с диска, если он существует."""
    if storage_name and default_storage.exists(storage_name):
        default_storage.delete(storage_name)


def _ensure_can_manage_lectures(user, course: Course) -> None:
    """Прерывает операцию, если пользователь не вправе вести лекции курса."""
    if not can_manage_lectures(user, course):
        raise PermissionDenied(
            'Недостаточно прав для управления лекциями этого курса.'
        )
