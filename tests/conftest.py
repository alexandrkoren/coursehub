"""Общие pytest-фикстуры для тестов CourseHub."""

import pytest

PASSWORD = 'TestPass123!'


@pytest.fixture
def user_password() -> str:
    """Пароль, с которым фикстуры создают пользователей."""
    return PASSWORD


@pytest.fixture
def make_user(db, django_user_model):
    """Фабрика пользователей с заданной ролью."""

    def _make_user(
        username: str = 'user',
        role: str = django_user_model.Role.STUDENT,
        password: str = PASSWORD,
        **kwargs,
    ):
        return django_user_model.objects.create_user(
            username=username,
            role=role,
            password=password,
            **kwargs,
        )

    return _make_user


@pytest.fixture
def student_user(make_user, django_user_model):
    """Авторизованный тестовый студент."""
    return make_user(username='student', role=django_user_model.Role.STUDENT)


@pytest.fixture
def teacher_user(make_user, django_user_model):
    """Тестовый преподаватель."""
    return make_user(username='teacher', role=django_user_model.Role.TEACHER)


@pytest.fixture
def admin_user(make_user, django_user_model):
    """Тестовый администратор."""
    return make_user(username='admin', role=django_user_model.Role.ADMIN)
