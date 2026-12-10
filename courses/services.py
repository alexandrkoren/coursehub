"""Сервисы приложения courses: права доступа и операции над лекциями."""

from django.core.exceptions import PermissionDenied
from django.core.files.storage import default_storage

from accounts.models import User

from .models import Course, CourseEnrollment, Lecture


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
