"""Тесты модели пользователя accounts.User."""

import pytest
from django.contrib.auth import get_user_model

pytestmark = pytest.mark.django_db


def test_auth_user_model_points_to_accounts_user():
    user_model = get_user_model()

    assert user_model._meta.app_label == 'accounts'
    assert user_model._meta.model_name == 'user'


def test_role_defaults_to_student():
    user_model = get_user_model()

    user = user_model.objects.create_user(username='newbie', password='TestPass123!')

    assert user.role == user_model.Role.STUDENT


def test_role_has_exactly_three_values():
    user_model = get_user_model()

    assert [value for value, _ in user_model.Role.choices] == [
        'admin',
        'teacher',
        'student',
    ]


@pytest.mark.parametrize(
    ('role', 'expected_label'),
    [
        ('admin', 'Администратор'),
        ('teacher', 'Преподаватель'),
        ('student', 'Студент'),
    ],
)
def test_get_role_display_returns_russian_label(role, expected_label):
    user = get_user_model()(username='somebody', role=role)

    assert user.get_role_display() == expected_label


def test_str_contains_username_and_role(make_user):
    user = make_user(username='ivan', role=get_user_model().Role.TEACHER)

    assert str(user) == 'ivan (Преподаватель)'
