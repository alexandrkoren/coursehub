"""Тесты контрольных работ: модель, генерация вариантов, прохождение и результаты.

Сеть полностью изолирована: единственная точка выхода в сеть
`courses.ai._request_completion` подменяется, реальный `.env` не читается.
"""

import json

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.urls import reverse

from courses import ai
from courses.forms import QuizForm
from courses.models import (
    QUIZ_MAX_QUESTION_COUNT,
    CourseEnrollment,
    Lecture,
    Quiz,
    QuizAttempt,
    QuizVariant,
)
from courses.services import (
    QuizGenerationError,
    build_quiz_material,
    generate_quiz_variants,
    take_quiz,
)

pytestmark = pytest.mark.django_db

QUIZ_TITLE = 'Контрольная работа'
MANAGER_FIXTURES = ['teacher_user', 'admin_user']
FOREIGN_FIXTURES = ['student_user', 'other_teacher']
ENV = {
    'TRAINING_BASE_URL': 'https://model.invalid/v1',
    'TRAINING_MODEL': 'test-model',
    'TRAINING_API_KEY': 'test-key',
}
OPTIONS = ['А', 'Б', 'В', 'Г']


@pytest.fixture
def media_root(settings, tmp_path):
    """Изолирует загруженные файлы во временном каталоге."""
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


@pytest.fixture
def other_teacher(make_user, django_user_model):
    """Преподаватель, не закреплённый за курсом."""
    return make_user(
        username='other_teacher',
        role=django_user_model.Role.TEACHER,
    )


@pytest.fixture
def enrolled_student(make_user, django_user_model, course):
    """Студент, записанный на тестовый курс."""
    student = make_user(
        username='enrolled_student',
        role=django_user_model.Role.STUDENT,
    )
    CourseEnrollment.objects.create(course=course, student=student)
    return student


@pytest.fixture
def second_student(make_user, django_user_model, course):
    """Второй студент, записанный на тестовый курс."""
    student = make_user(
        username='second_student',
        role=django_user_model.Role.STUDENT,
    )
    CourseEnrollment.objects.create(course=course, student=student)
    return student


@pytest.fixture
def stranger_student(make_user, django_user_model):
    """Студент, не записанный ни на один курс."""
    return make_user(
        username='stranger_student',
        role=django_user_model.Role.STUDENT,
    )


@pytest.fixture
def quiz(course, lecture):
    """Контрольная работа курса по одной лекции."""
    quiz = Quiz.objects.create(
        course=course,
        title=QUIZ_TITLE,
        question_count=2,
    )
    quiz.lectures.set([lecture])
    return quiz


@pytest.fixture
def ai_env(monkeypatch, tmp_path):
    """Задаёт параметры подключения и прячет реальный `.env` проекта."""
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(ai, '_env_file_path', lambda: tmp_path / 'absent.env')
    return ENV


@pytest.fixture
def ai_env_without_values(monkeypatch, tmp_path):
    """Убирает все параметры подключения к модели."""
    for name in ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(ai, '_env_file_path', lambda: tmp_path / 'absent.env')


@pytest.fixture
def fake_model(monkeypatch):
    """Подменяет обращение к сети и запоминает отправленный запрос."""
    calls: list[dict] = []
    response = {'payload': variants_payload(1, 1)}

    def _request_completion(payload, *, api_key, base_url):
        calls.append(
            {'payload': payload, 'api_key': api_key, 'base_url': base_url}
        )
        content = response['payload']
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False)
        return {'choices': [{'message': {'content': content}}]}

    monkeypatch.setattr(ai, '_request_completion', _request_completion)
    return {'calls': calls, 'response': response}


def variants_payload(
    variants_count: int,
    question_count: int,
    correct: int = 0,
) -> dict:
    """Собирает ответ модели в ожидаемом JSON-формате."""
    return {
        'variants': [
            {
                'questions': [
                    {
                        'text': f'Вопрос {variant}-{index}',
                        'options': list(OPTIONS),
                        'correct': correct,
                    }
                    for index in range(question_count)
                ]
            }
            for variant in range(1, variants_count + 1)
        ]
    }


def make_variant(
    quiz,
    number: int = 1,
    question_count: int = 2,
    correct: int = 0,
) -> QuizVariant:
    """Создаёт вариант работы с предсказуемыми вопросами."""
    return QuizVariant.objects.create(
        quiz=quiz,
        number=number,
        questions=[
            {
                'text': f'Вопрос {number}-{index}',
                'options': list(OPTIONS),
                'correct': correct,
            }
            for index in range(question_count)
        ],
    )


def answer_data(answers) -> dict:
    """Собирает данные формы прохождения из списка выбранных вариантов."""
    return {
        f'question-{index}': str(answer)
        for index, answer in enumerate(answers)
    }


class TestQuizModels:
    """Модели работ: связи, ограничения и вычисляемые свойства."""

    def test_quiz_links_course_and_lectures(self, quiz, lecture, course):
        assert quiz.course == course
        assert list(quiz.lectures.all()) == [lecture]
        assert list(lecture.quizzes.all()) == [quiz]

    @pytest.mark.parametrize('question_count', [0, QUIZ_MAX_QUESTION_COUNT + 1])
    def test_question_count_is_validated(self, course, question_count):
        quiz = Quiz(
            course=course,
            title=QUIZ_TITLE,
            question_count=question_count,
        )

        with pytest.raises(ValidationError):
            quiz.full_clean()

    def test_quiz_str(self, quiz):
        assert str(quiz) == f'{quiz.course.title}: {QUIZ_TITLE}'

    def test_variant_str(self, quiz):
        variant = make_variant(quiz, number=3)

        assert str(variant) == f'{QUIZ_TITLE} — вариант 3'

    def test_variant_numbers_are_unique(self, quiz):
        make_variant(quiz, number=1)

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                make_variant(quiz, number=1)

    def test_attempt_is_unique_per_student(self, quiz, enrolled_student):
        variant = make_variant(quiz)
        QuizAttempt.objects.create(
            quiz=quiz,
            variant=variant,
            student=enrolled_student,
            answers=[0, 0],
            score=2,
            max_score=2,
        )

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                QuizAttempt.objects.create(
                    quiz=quiz,
                    variant=variant,
                    student=enrolled_student,
                    answers=[1, 1],
                    score=0,
                    max_score=2,
                )

    def test_attempt_percent(self, quiz, enrolled_student):
        attempt = QuizAttempt.objects.create(
            quiz=quiz,
            variant=make_variant(quiz),
            student=enrolled_student,
            answers=[0, 1],
            score=1,
            max_score=2,
        )

        assert attempt.percent == 50
        assert str(attempt).startswith('enrolled_student: ')


class TestQuizForm:
    """Форма создания контрольной работы."""

    def test_lectures_are_limited_to_the_course(
        self,
        course,
        course_factory,
        lecture,
    ):
        foreign_course = course_factory(title='Чужой курс', teacher=None)
        foreign_lecture = Lecture.objects.create(
            course=foreign_course,
            title='Чужая лекция',
            content='Текст',
        )

        form = QuizForm(course=course)

        assert list(form.fields['lectures'].queryset) == [lecture]
        assert foreign_lecture not in form.fields['lectures'].queryset

    def test_form_requires_lectures(self, course):
        form = QuizForm(
            data={'title': QUIZ_TITLE, 'question_count': 2},
            course=course,
        )

        assert not form.is_valid()
        assert 'lectures' in form.errors

    @pytest.mark.parametrize('question_count', [0, QUIZ_MAX_QUESTION_COUNT + 1])
    def test_form_rejects_question_count_out_of_range(
        self,
        course,
        lecture,
        question_count,
    ):
        form = QuizForm(
            data={
                'title': QUIZ_TITLE,
                'question_count': question_count,
                'lectures': [lecture.pk],
            },
            course=course,
        )

        assert not form.is_valid()
        assert 'question_count' in form.errors

    def test_form_is_valid(self, course, lecture):
        form = QuizForm(
            data={
                'title': QUIZ_TITLE,
                'question_count': 3,
                'lectures': [lecture.pk],
            },
            course=course,
        )

        assert form.is_valid(), form.errors


class TestQuizPermissions:
    """Права на управление работами и на просмотр страниц."""

    def test_anonymous_is_redirected_to_login(self, client, course, quiz):
        assert client.get(
            reverse('courses:quiz_create', args=[course.pk])
        ).status_code == 302
        assert client.get(quiz.get_absolute_url()).status_code == 302
        assert client.post(
            reverse('courses:quiz_generate', args=[quiz.pk])
        ).status_code == 302
        assert client.get(
            reverse('courses:quiz_take', args=[quiz.pk])
        ).status_code == 302

    @pytest.mark.parametrize('viewer_fixture', FOREIGN_FIXTURES)
    def test_foreign_roles_cannot_manage(
        self,
        client,
        request,
        course,
        quiz,
        viewer_fixture,
    ):
        client.force_login(request.getfixturevalue(viewer_fixture))

        assert client.get(
            reverse('courses:quiz_create', args=[course.pk])
        ).status_code == 403
        assert client.post(
            reverse('courses:quiz_generate', args=[quiz.pk])
        ).status_code == 403
        assert client.post(
            reverse('courses:quiz_delete', args=[quiz.pk])
        ).status_code == 403

    @pytest.mark.parametrize('viewer_fixture', MANAGER_FIXTURES)
    def test_managers_open_creation_form(
        self,
        client,
        request,
        course,
        viewer_fixture,
    ):
        client.force_login(request.getfixturevalue(viewer_fixture))

        response = client.get(reverse('courses:quiz_create', args=[course.pk]))

        assert response.status_code == 200
        assert 'Лекции, на которые опирается работа' in response.content.decode()

    @pytest.mark.parametrize('viewer_fixture', MANAGER_FIXTURES)
    def test_managers_see_variants_with_answers(
        self,
        client,
        request,
        quiz,
        viewer_fixture,
    ):
        make_variant(quiz)
        client.force_login(request.getfixturevalue(viewer_fixture))

        content = client.get(quiz.get_absolute_url()).content.decode()

        assert 'Вариант 1' in content
        assert 'Правильный ответ' in content
        assert 'Сгенерировать тест' in content

    def test_student_does_not_see_variants_or_answers(
        self,
        client,
        enrolled_student,
        quiz,
    ):
        make_variant(quiz)
        client.force_login(enrolled_student)

        content = client.get(quiz.get_absolute_url()).content.decode()

        assert 'Правильный ответ' not in content
        assert 'Вопрос 1-0' not in content
        assert 'Сгенерировать тест' not in content


class TestGenerateQuizVariants:
    """Генерация вариантов: количество, содержимое и обработка сбоев."""

    def test_variants_match_enrolled_students(
        self,
        teacher_user,
        quiz,
        enrolled_student,
        second_student,
        ai_env,
        fake_model,
    ):
        fake_model['response']['payload'] = variants_payload(2, 2)

        count = generate_quiz_variants(teacher_user, quiz)

        assert count == 2
        assert quiz.variants.count() == quiz.course.students.count() == 2
        assert list(quiz.variants.values_list('number', flat=True)) == [1, 2]
        questions = quiz.variants.get(number=1).questions
        assert len(questions) == quiz.question_count
        assert questions[0]['options'] == OPTIONS
        assert questions[0]['correct'] == 0

    def test_request_asks_for_variants_and_questions(
        self,
        teacher_user,
        quiz,
        enrolled_student,
        second_student,
        ai_env,
        fake_model,
    ):
        fake_model['response']['payload'] = variants_payload(2, 2)

        generate_quiz_variants(teacher_user, quiz)
        call = fake_model['calls'][0]

        assert call['payload']['model'] == ENV['TRAINING_MODEL']
        assert call['api_key'] == ENV['TRAINING_API_KEY']
        assert 'ровно 2 вариантов' in call['payload']['messages'][0]['content']
        assert 'ровно 2 вопросов' in call['payload']['messages'][0]['content']
        assert 'Содержание лекции' in call['payload']['messages'][-1]['content']

    def test_generation_requires_enrolled_students(
        self,
        teacher_user,
        quiz,
        ai_env,
        fake_model,
    ):
        with pytest.raises(QuizGenerationError, match='ни один студент'):
            generate_quiz_variants(teacher_user, quiz)

        assert not quiz.variants.exists()
        assert fake_model['calls'] == []

    def test_regeneration_replaces_previous_variants(
        self,
        teacher_user,
        quiz,
        enrolled_student,
        ai_env,
        fake_model,
    ):
        make_variant(quiz, number=1)
        fake_model['response']['payload'] = variants_payload(1, 2)

        generate_quiz_variants(teacher_user, quiz)

        assert quiz.variants.count() == 1

    def test_regeneration_is_blocked_after_attempt(
        self,
        teacher_user,
        quiz,
        enrolled_student,
        ai_env,
        fake_model,
    ):
        variant = make_variant(quiz)
        QuizAttempt.objects.create(
            quiz=quiz,
            variant=variant,
            student=enrolled_student,
            answers=[0, 0],
            score=2,
            max_score=2,
        )

        with pytest.raises(QuizGenerationError, match='перегенерация'):
            generate_quiz_variants(teacher_user, quiz)

        assert list(quiz.variants.all()) == [variant]
        assert fake_model['calls'] == []

    @pytest.mark.parametrize(
        'payload',
        [
            variants_payload(3, 2),
            'не json',
            {
                'variants': [
                    {
                        'questions': [
                            {'text': 'Вопрос', 'options': OPTIONS, 'correct': 9}
                        ]
                    }
                ]
            },
            {'variants': [{'questions': []}]},
        ],
    )
    def test_bad_model_answer_keeps_database_untouched(
        self,
        teacher_user,
        quiz,
        enrolled_student,
        ai_env,
        fake_model,
        payload,
    ):
        make_variant(quiz, number=1)
        fake_model['response']['payload'] = payload

        with pytest.raises(ai.AiGenerationError):
            generate_quiz_variants(teacher_user, quiz)

        assert list(quiz.variants.values_list('number', flat=True)) == [1]

    def test_service_checks_permissions(self, enrolled_student, quiz):
        with pytest.raises(PermissionDenied):
            generate_quiz_variants(enrolled_student, quiz)

    def test_material_includes_lecture_content(self, quiz, lecture):
        material = build_quiz_material(quiz)

        assert f'Лекция: {lecture.title}' in material
        assert lecture.content in material

    def test_material_includes_text_document(self, quiz, lecture, media_root):
        lecture.document = SimpleUploadedFile(
            'lecture.md',
            '# Материал лекции'.encode('utf-8'),
        )
        lecture.save()

        assert 'Материал лекции' in build_quiz_material(quiz)

    def test_material_skips_pdf_document(self, quiz, lecture, media_root):
        lecture.document = SimpleUploadedFile('lecture.pdf', b'%PDF-1.4 demo')
        lecture.save()

        material = build_quiz_material(quiz)

        assert 'Содержание лекции' in material
        assert '%PDF' not in material


class TestQuizGenerateView:
    """Кнопка «Сгенерировать тест» на странице работы."""

    def test_teacher_generates_variants(
        self,
        client,
        teacher_user,
        quiz,
        enrolled_student,
        ai_env,
        fake_model,
    ):
        fake_model['response']['payload'] = variants_payload(1, 2)
        client.force_login(teacher_user)

        response = client.post(reverse('courses:quiz_generate', args=[quiz.pk]))

        assert response.status_code == 302
        assert quiz.variants.count() == quiz.course.students.count() == 1

    def test_get_is_not_allowed(self, client, teacher_user, quiz):
        client.force_login(teacher_user)

        assert client.get(
            reverse('courses:quiz_generate', args=[quiz.pk])
        ).status_code == 405

    def test_message_without_enrolled_students(
        self,
        client,
        teacher_user,
        quiz,
        ai_env,
        fake_model,
    ):
        client.force_login(teacher_user)

        response = client.post(
            reverse('courses:quiz_generate', args=[quiz.pk]),
            follow=True,
        )

        assert 'ни один студент' in response.content.decode()
        assert not quiz.variants.exists()

    def test_message_when_model_is_not_configured(
        self,
        client,
        teacher_user,
        quiz,
        enrolled_student,
        ai_env_without_values,
    ):
        client.force_login(teacher_user)

        response = client.post(
            reverse('courses:quiz_generate', args=[quiz.pk]),
            follow=True,
        )

        assert ai.AI_NOT_CONFIGURED_ERROR in response.content.decode()
        assert not quiz.variants.exists()

    def test_error_message_has_no_secrets(
        self,
        client,
        teacher_user,
        quiz,
        enrolled_student,
        ai_env,
        fake_model,
    ):
        fake_model['response']['payload'] = 'не json'
        client.force_login(teacher_user)

        response = client.post(
            reverse('courses:quiz_generate', args=[quiz.pk]),
            follow=True,
        )
        body = response.content.decode()

        assert ENV['TRAINING_API_KEY'] not in body
        assert 'model.invalid' not in body
        assert 'Bearer' not in body


class TestQuizTakeView:
    """Прохождение работы студентом."""

    @pytest.fixture
    def variant(self, quiz):
        return make_variant(quiz, correct=0)

    def test_stranger_student_is_forbidden(
        self,
        client,
        stranger_student,
        quiz,
        variant,
    ):
        client.force_login(stranger_student)

        assert client.get(
            reverse('courses:quiz_take', args=[quiz.pk])
        ).status_code == 403
        assert client.post(
            reverse('courses:quiz_take', args=[quiz.pk]),
            answer_data([0, 0]),
        ).status_code == 403
        assert not QuizAttempt.objects.exists()

    @pytest.mark.parametrize('viewer_fixture', MANAGER_FIXTURES)
    def test_managers_cannot_take_quiz(
        self,
        client,
        request,
        quiz,
        variant,
        viewer_fixture,
    ):
        client.force_login(request.getfixturevalue(viewer_fixture))

        assert client.get(
            reverse('courses:quiz_take', args=[quiz.pk])
        ).status_code == 403

    def test_unknown_quiz_is_not_found(self, client, enrolled_student):
        client.force_login(enrolled_student)

        assert client.get(
            reverse('courses:quiz_take', args=[9999])
        ).status_code == 404

    def test_take_page_hides_correct_answers(
        self,
        client,
        enrolled_student,
        quiz,
        variant,
    ):
        client.force_login(enrolled_student)

        content = client.get(
            reverse('courses:quiz_take', args=[quiz.pk])
        ).content.decode()

        assert 'Вопрос 1-0' in content
        assert 'Правильный ответ' not in content
        assert 'correct' not in content

    def test_all_correct_answers_give_full_score(
        self,
        client,
        enrolled_student,
        quiz,
        variant,
    ):
        client.force_login(enrolled_student)

        response = client.post(
            reverse('courses:quiz_take', args=[quiz.pk]),
            answer_data([0, 0]),
        )

        attempt = QuizAttempt.objects.get()
        assert response.status_code == 302
        assert attempt.score == 2
        assert attempt.max_score == 2
        assert attempt.answers == [0, 0]

    def test_partial_answers_are_scored(
        self,
        client,
        enrolled_student,
        quiz,
        variant,
    ):
        client.force_login(enrolled_student)

        client.post(
            reverse('courses:quiz_take', args=[quiz.pk]),
            answer_data([0, 1]),
        )

        assert QuizAttempt.objects.get().score == 1

    def test_incomplete_answers_are_rejected(
        self,
        client,
        enrolled_student,
        quiz,
        variant,
    ):
        client.force_login(enrolled_student)

        response = client.post(
            reverse('courses:quiz_take', args=[quiz.pk]),
            {'question-0': '0'},
        )

        assert response.status_code == 200
        assert 'Ответьте на все вопросы работы.' in response.content.decode()
        assert not QuizAttempt.objects.exists()

    def test_second_attempt_is_not_recorded(
        self,
        client,
        enrolled_student,
        quiz,
        variant,
    ):
        client.force_login(enrolled_student)
        client.post(
            reverse('courses:quiz_take', args=[quiz.pk]),
            answer_data([0, 0]),
        )

        response = client.post(
            reverse('courses:quiz_take', args=[quiz.pk]),
            answer_data([1, 1]),
        )

        assert response.status_code == 302
        assert QuizAttempt.objects.count() == 1
        assert QuizAttempt.objects.get().score == 2

    def test_take_page_redirects_to_result_after_attempt(
        self,
        client,
        enrolled_student,
        quiz,
        variant,
    ):
        client.force_login(enrolled_student)
        client.post(
            reverse('courses:quiz_take', args=[quiz.pk]),
            answer_data([0, 0]),
        )
        attempt = QuizAttempt.objects.get()

        response = client.get(reverse('courses:quiz_take', args=[quiz.pk]))

        assert response.status_code == 302
        assert reverse('courses:quiz_result', args=[attempt.pk]) in response.url

    def test_variants_are_shared_by_fewest_attempts(
        self,
        client,
        enrolled_student,
        second_student,
        quiz,
    ):
        first_variant = make_variant(quiz, number=1, correct=0)
        second_variant = make_variant(quiz, number=2, correct=1)

        client.force_login(enrolled_student)
        client.post(
            reverse('courses:quiz_take', args=[quiz.pk]),
            answer_data([0, 0]),
        )
        client.force_login(second_student)
        client.post(
            reverse('courses:quiz_take', args=[quiz.pk]),
            answer_data([1, 1]),
        )

        assert QuizAttempt.objects.get(student=enrolled_student).variant == first_variant
        assert QuizAttempt.objects.get(student=second_student).variant == second_variant

    def test_service_blocks_stranger_student(self, stranger_student, quiz):
        make_variant(quiz)

        with pytest.raises(PermissionDenied):
            take_quiz(stranger_student, quiz, [0, 0])


class TestQuizResultView:
    """Результат прохождения работы."""

    @pytest.fixture
    def attempt(self, quiz, enrolled_student):
        return QuizAttempt.objects.create(
            quiz=quiz,
            variant=make_variant(quiz, correct=1),
            student=enrolled_student,
            answers=[1, 0],
            score=1,
            max_score=2,
        )

    def test_student_sees_own_result(self, client, enrolled_student, attempt):
        client.force_login(enrolled_student)

        content = client.get(
            reverse('courses:quiz_result', args=[attempt.pk])
        ).content.decode()

        assert 'Оценка: 1 из 2 (50%)' in content
        assert 'Вопрос 1-0' in content
        assert 'Правильный ответ' in content

    def test_stranger_student_gets_not_found(
        self,
        client,
        stranger_student,
        attempt,
    ):
        client.force_login(stranger_student)

        assert client.get(
            reverse('courses:quiz_result', args=[attempt.pk])
        ).status_code == 404

    def test_course_teacher_sees_attempt(self, client, teacher_user, attempt):
        client.force_login(teacher_user)

        assert client.get(
            reverse('courses:quiz_result', args=[attempt.pk])
        ).status_code == 200

    def test_other_teacher_gets_not_found(self, client, other_teacher, attempt):
        client.force_login(other_teacher)

        assert client.get(
            reverse('courses:quiz_result', args=[attempt.pk])
        ).status_code == 404

    def test_anonymous_is_redirected(self, client, attempt):
        assert client.get(
            reverse('courses:quiz_result', args=[attempt.pk])
        ).status_code == 302


class TestQuizDeleteView:
    """Удаление работы преподавателем."""

    def test_teacher_deletes_quiz_with_variants(
        self,
        client,
        teacher_user,
        quiz,
        enrolled_student,
    ):
        make_variant(quiz)
        client.force_login(teacher_user)

        response = client.post(reverse('courses:quiz_delete', args=[quiz.pk]))

        assert response.status_code == 302
        assert not Quiz.objects.exists()
        assert not QuizVariant.objects.exists()


class TestQuizSectionOnCoursePage:
    """Раздел «Контрольные работы» на странице курса."""

    @pytest.mark.parametrize(
        'viewer_fixture',
        ['student_user', 'other_teacher', 'teacher_user', 'admin_user'],
    )
    def test_section_is_visible_for_authenticated_users(
        self,
        client,
        request,
        course,
        quiz,
        viewer_fixture,
    ):
        client.force_login(request.getfixturevalue(viewer_fixture))

        content = client.get(course.get_absolute_url()).content.decode()

        assert 'Контрольные работы' in content
        assert QUIZ_TITLE in content

    def test_add_link_is_hidden_from_students(
        self,
        client,
        course,
        quiz,
        enrolled_student,
    ):
        client.force_login(enrolled_student)

        content = client.get(course.get_absolute_url()).content.decode()

        assert 'Добавить контрольную работу' not in content

    def test_add_link_is_visible_for_teacher(
        self,
        client,
        course,
        quiz,
        teacher_user,
    ):
        client.force_login(teacher_user)

        content = client.get(course.get_absolute_url()).content.decode()

        assert 'Добавить контрольную работу' in content

    def test_enrolled_student_sees_take_link(
        self,
        client,
        course,
        quiz,
        enrolled_student,
    ):
        make_variant(quiz)
        client.force_login(enrolled_student)

        content = client.get(course.get_absolute_url()).content.decode()

        assert 'Пройти тест' in content
        assert reverse('courses:quiz_take', args=[quiz.pk]) in content

    def test_student_without_variants_has_no_take_link(
        self,
        client,
        course,
        quiz,
        enrolled_student,
    ):
        client.force_login(enrolled_student)

        content = client.get(course.get_absolute_url()).content.decode()

        assert 'Пройти тест' not in content

    def test_student_sees_result_link_after_attempt(
        self,
        client,
        course,
        quiz,
        enrolled_student,
    ):
        attempt = QuizAttempt.objects.create(
            quiz=quiz,
            variant=make_variant(quiz),
            student=enrolled_student,
            answers=[0, 0],
            score=2,
            max_score=2,
        )
        client.force_login(enrolled_student)

        content = client.get(course.get_absolute_url()).content.decode()

        assert 'Результат: 2 из 2' in content
        assert reverse('courses:quiz_result', args=[attempt.pk]) in content


class TestQuizRoutes:
    """Адреса страниц контрольных работ и целостность прежних маршрутов."""

    @pytest.mark.parametrize(
        ('name', 'kwargs', 'path'),
        [
            ('quiz_create', {'course_pk': 1}, '/courses/1/quizzes/create/'),
            ('quiz_detail', {'pk': 5}, '/courses/quizzes/5/'),
            ('quiz_generate', {'pk': 5}, '/courses/quizzes/5/generate/'),
            ('quiz_delete', {'pk': 5}, '/courses/quizzes/5/delete/'),
            ('quiz_take', {'pk': 5}, '/courses/quizzes/5/take/'),
            ('quiz_result', {'pk': 7}, '/courses/quizzes/attempts/7/'),
        ],
    )
    def test_routes(self, name, kwargs, path):
        assert reverse(f'courses:{name}', kwargs=kwargs) == path

    def test_lecture_routes_are_intact(self):
        assert (
            reverse('courses:lecture_update', args=[5])
            == '/courses/lectures/5/update/'
        )
        assert (
            reverse('courses:lecture_document_download', args=[5])
            == '/courses/lectures/5/document/'
        )
        assert (
            reverse('courses:lecture_generate_content')
            == '/courses/lectures/generate-content/'
        )
