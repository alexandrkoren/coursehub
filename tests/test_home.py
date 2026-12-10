"""Тесты корневой страницы-заглушки."""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_home_available_for_anonymous(client):
    response = client.get(reverse('home'))

    assert response.status_code == 200
    assert 'CourseHub' in response.content.decode()
    assert reverse('accounts:login') in response.content.decode()


def test_home_shows_authenticated_student(client, student_user, user_password):
    client.login(username=student_user.username, password=user_password)

    response = client.get(reverse('home'))

    content = response.content.decode()
    assert response.status_code == 200
    assert student_user.username in content
    assert student_user.get_role_display() in content
    assert reverse('accounts:logout') in content
