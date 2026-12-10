"""Тесты корневого маршрута: корень ведёт на список курсов."""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_root_redirects_to_course_index(client):
    response = client.get(reverse('home'))

    assert response.status_code == 302
    assert response.url == reverse('courses:index')


def test_root_leads_anonymous_to_login(client):
    response = client.get(reverse('home'))

    assert response.status_code == 302

    followed = client.get(response.url)

    assert followed.status_code == 302
    assert followed.url.startswith(reverse('accounts:login'))
    assert reverse('courses:index') in followed.url


def test_root_leads_authenticated_student_to_course_list(
    client,
    student_user,
    user_password,
):
    client.login(username=student_user.username, password=user_password)

    response = client.get(reverse('home'), follow=True)

    assert response.redirect_chain == [(reverse('courses:index'), 302)]
    assert response.status_code == 200

