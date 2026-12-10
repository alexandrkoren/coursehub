"""Тесты регистрации, входа и выхода."""

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

pytestmark = pytest.mark.django_db

PASSWORD = 'TestPass123!'

SIGNUP_DATA = {
    'username': 'newstudent',
    'email': 'newstudent@example.com',
    'password1': PASSWORD,
    'password2': PASSWORD,
}


def test_signup_page_available_for_anonymous(client):
    response = client.get(reverse('accounts:signup'))

    assert response.status_code == 200
    assert 'accounts/signup.html' in [t.name for t in response.templates]


def test_login_page_available_for_anonymous(client):
    response = client.get(reverse('accounts:login'))

    assert response.status_code == 200
    assert 'accounts/login.html' in [t.name for t in response.templates]


def test_signup_creates_student_and_logs_in(client):
    response = client.post(reverse('accounts:signup'), SIGNUP_DATA)

    assert response.status_code == 302
    assert response.url == reverse('home')

    user = get_user_model().objects.get(username=SIGNUP_DATA['username'])
    assert user.role == get_user_model().Role.STUDENT
    assert user.email == SIGNUP_DATA['email']
    assert user.password != PASSWORD
    assert user.check_password(PASSWORD) is True
    assert client.session['_auth_user_id'] == str(user.pk)


def test_signup_ignores_role_submitted_by_user(client):
    response = client.post(
        reverse('accounts:signup'),
        {**SIGNUP_DATA, 'role': 'admin'},
    )

    assert response.status_code == 302
    user = get_user_model().objects.get(username=SIGNUP_DATA['username'])
    assert user.role == get_user_model().Role.STUDENT


def test_signup_rejects_duplicate_username(client, student_user):
    users_count = get_user_model().objects.count()

    response = client.post(
        reverse('accounts:signup'),
        {**SIGNUP_DATA, 'username': student_user.username},
    )

    assert response.status_code == 200
    assert 'username' in response.context['form'].errors
    assert get_user_model().objects.count() == users_count


def test_signup_rejects_duplicate_email_case_insensitive(client, teacher_user):
    teacher_user.email = 'teacher@example.com'
    teacher_user.save(update_fields=['email'])
    users_count = get_user_model().objects.count()

    response = client.post(
        reverse('accounts:signup'),
        {**SIGNUP_DATA, 'email': 'Teacher@Example.com'},
    )

    assert response.status_code == 200
    assert 'email' in response.context['form'].errors
    assert get_user_model().objects.count() == users_count


def test_signup_rejects_mismatched_passwords(client):
    response = client.post(
        reverse('accounts:signup'),
        {**SIGNUP_DATA, 'password2': 'AnotherPass456!'},
    )

    assert response.status_code == 200
    assert 'password2' in response.context['form'].errors
    assert not get_user_model().objects.filter(username=SIGNUP_DATA['username']).exists()


def test_signup_rejects_empty_username(client):
    response = client.post(
        reverse('accounts:signup'),
        {**SIGNUP_DATA, 'username': ''},
    )

    assert response.status_code == 200
    assert 'username' in response.context['form'].errors
    assert not get_user_model().objects.filter(email=SIGNUP_DATA['email']).exists()


def test_signup_requires_email(client):
    response = client.post(
        reverse('accounts:signup'),
        {**SIGNUP_DATA, 'email': ''},
    )

    assert response.status_code == 200
    assert 'email' in response.context['form'].errors
    assert not get_user_model().objects.filter(username=SIGNUP_DATA['username']).exists()


def test_login_redirects_to_home(client, student_user, user_password):
    response = client.post(
        reverse('accounts:login'),
        {'username': student_user.username, 'password': user_password},
    )

    assert response.status_code == 302
    assert response.url == reverse('home')
    assert client.session['_auth_user_id'] == str(student_user.pk)


def test_login_with_wrong_password_keeps_user_anonymous(client, student_user):
    response = client.post(
        reverse('accounts:login'),
        {'username': student_user.username, 'password': 'WrongPass999!'},
    )

    assert response.status_code == 200
    assert response.context['form'].errors
    assert '_auth_user_id' not in client.session


def test_logout_get_is_not_allowed(client, student_user, user_password):
    client.login(username=student_user.username, password=user_password)

    response = client.get(reverse('accounts:logout'))

    assert response.status_code == 405
    assert client.session['_auth_user_id'] == str(student_user.pk)


def test_logout_post_logs_out(client, student_user, user_password):
    client.login(username=student_user.username, password=user_password)

    response = client.post(reverse('accounts:logout'))

    assert response.status_code == 302
    assert response.url == reverse('home')
    assert '_auth_user_id' not in client.session


def test_admin_user_changelist_available_for_superuser(client, make_user):
    superuser = make_user(
        username='root',
        role=get_user_model().Role.ADMIN,
        is_staff=True,
        is_superuser=True,
    )
    client.force_login(superuser)

    response = client.get(reverse('admin:accounts_user_changelist'))

    assert response.status_code == 200
    assert superuser.username in response.content.decode()


def test_admin_user_changelist_denied_for_anonymous(client):
    changelist_url = reverse('admin:accounts_user_changelist')

    response = client.get(changelist_url)

    assert response.status_code == 302
    assert response.url == f"{reverse('admin:login')}?next={changelist_url}"
