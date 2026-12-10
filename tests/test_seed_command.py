"""Тесты management-команды seed_demo и модуля демонстрационных данных."""

from io import StringIO

import pytest
from django.contrib.auth import authenticate
from django.core.management import call_command
from django.core.management.base import CommandError

from courses.models import Course, Lecture
from courses.seeds import (
    SEED_COURSES,
    SEED_PASSWORD_DEFAULT,
    SEED_STUDENTS,
    SEED_TEACHERS,
    clear_seed_data,
    seed_demo_data,
)

pytestmark = pytest.mark.django_db

STUDENT_COUNT = len(SEED_STUDENTS)
TEACHER_COUNT = len(SEED_TEACHERS)
COURSE_COUNT = len(SEED_COURSES)
COURSES_WITHOUT_TEACHER = ('Базы данных и SQL', 'Тестирование и качество кода')


class TestSeedCommand:
    """Проверки состава создаваемых данных."""

    def test_command_creates_expected_objects(self, django_user_model):
        call_command('seed_demo', stdout=StringIO())

        assert (
            django_user_model.objects.filter(
                role=django_user_model.Role.STUDENT
            ).count()
            == STUDENT_COUNT
        )
        assert (
            django_user_model.objects.filter(
                role=django_user_model.Role.TEACHER
            ).count()
            == TEACHER_COUNT
        )
        assert Course.objects.count() == COURSE_COUNT

    def test_command_creates_no_lectures(self):
        call_command('seed_demo', stdout=StringIO())

        assert Lecture.objects.count() == 0

    def test_courses_are_assigned_to_teachers(self, django_user_model):
        call_command('seed_demo', stdout=StringIO())

        for username in ('teacher_ivanov', 'teacher_petrova', 'teacher_smirnov'):
            teacher = django_user_model.objects.get(username=username)
            assert teacher.courses.count() == 1

        for title in COURSES_WITHOUT_TEACHER:
            assert Course.objects.get(title=title).teacher is None

        teachers = django_user_model.objects.exclude(courses=None)
        assert teachers.count() == TEACHER_COUNT
        assert all(
            teacher.role == django_user_model.Role.TEACHER for teacher in teachers
        )

    def test_seeded_users_can_authenticate(self, django_user_model):
        call_command('seed_demo', stdout=StringIO())

        for username in ('student_01', 'teacher_ivanov'):
            user = authenticate(username=username, password=SEED_PASSWORD_DEFAULT)
            assert user is not None
            assert user.username == username

        assert not django_user_model.objects.filter(is_active=False).exists()

    def test_seeded_users_have_no_admin_access(self, django_user_model):
        call_command('seed_demo', stdout=StringIO())

        seeded = django_user_model.objects.all()
        seeded_students_and_teachers = seeded.exclude(
            role=django_user_model.Role.ADMIN
        )
        assert seeded_students_and_teachers.exists()
        assert not seeded.filter(is_staff=True).exists()
        assert not seeded.filter(role=django_user_model.Role.ADMIN).exists()


class TestSeedIdempotency:
    """Повторный запуск сидов не должен создавать дубликаты."""

    def test_command_is_idempotent(self):
        first = seed_demo_data()
        second = seed_demo_data()

        assert first['students_created'] == STUDENT_COUNT
        assert first['teachers_created'] == TEACHER_COUNT
        assert first['courses_created'] == COURSE_COUNT
        assert second['students_created'] == 0
        assert second['teachers_created'] == 0
        assert second['courses_created'] == 0
        assert second['students_existing'] == STUDENT_COUNT
        assert second['teachers_existing'] == TEACHER_COUNT
        assert second['courses_existing'] == COURSE_COUNT

    def test_repeated_command_keeps_counts(self, django_user_model):
        call_command('seed_demo', stdout=StringIO())
        call_command('seed_demo', stdout=StringIO())

        assert Course.objects.count() == COURSE_COUNT
        assert django_user_model.objects.count() == STUDENT_COUNT + TEACHER_COUNT


class TestSeedClearing:
    """Флаг --clear удаляет только данные сидов."""

    def test_clear_removes_only_seed_data(
        self,
        make_user,
        course_factory,
        django_user_model,
    ):
        outsider = make_user(username='outsider')
        foreign_course = course_factory(title='Чужой курс')
        call_command('seed_demo', stdout=StringIO())
        seeded_student_pk = django_user_model.objects.get(
            username='student_01'
        ).pk

        call_command('seed_demo', '--clear', stdout=StringIO())

        assert not django_user_model.objects.filter(pk=seeded_student_pk).exists()
        assert django_user_model.objects.filter(pk=outsider.pk).exists()
        assert Course.objects.filter(pk=foreign_course.pk).exists()
        assert Course.objects.count() == COURSE_COUNT + 1
        assert (
            django_user_model.objects.count() == STUDENT_COUNT + TEACHER_COUNT + 1
        )

    def test_clear_seed_data_returns_counters(self, django_user_model):
        seed_demo_data()

        removed = clear_seed_data()

        assert removed['courses_deleted'] == COURSE_COUNT
        assert removed['users_deleted'] == STUDENT_COUNT + TEACHER_COUNT
        assert Course.objects.count() == 0
        assert django_user_model.objects.count() == 0


class TestSeedOptions:
    """Параметры командной строки."""

    def test_password_option_is_applied(self):
        call_command('seed_demo', '--password', 'Other123!', stdout=StringIO())

        assert authenticate(username='student_01', password='Other123!') is not None
        assert (
            authenticate(username='student_01', password=SEED_PASSWORD_DEFAULT)
            is None
        )

    def test_empty_password_raises_command_error(self):
        with pytest.raises(CommandError):
            call_command('seed_demo', '--password', '   ', stdout=StringIO())
