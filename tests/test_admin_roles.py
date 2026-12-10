"""Тесты ролей, прав доступа и массовых действий в админке."""

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from accounts.services import assign_role

pytestmark = pytest.mark.django_db

CHANGELIST_URL = reverse('admin:accounts_user_changelist')


def _post_action(client, users, action: str, follow: bool = True):
    """Отправляет массовое действие из списка пользователей."""
    return client.post(
        CHANGELIST_URL,
        {
            'action': action,
            '_selected_action': [str(user.pk) for user in users],
            'index': '0',
        },
        follow=follow,
    )


class TestStaffFlagSync:
    """Флаг доступа в админку вычисляется из роли."""

    def test_admin_role_grants_staff_flag(self, make_user, django_user_model):
        user = make_user(username='adm', role=django_user_model.Role.ADMIN)

        assert user.is_staff is True
        assert user.has_admin_access is True

    def test_demotion_from_admin_revokes_staff_flag(self, admin_user, django_user_model):
        admin_user.role = django_user_model.Role.TEACHER
        admin_user.save()

        assert admin_user.is_staff is False
        assert admin_user.has_admin_access is False

    def test_save_with_update_fields_syncs_staff_flag(self, admin_user, django_user_model):
        admin_user.role = django_user_model.Role.STUDENT
        admin_user.save(update_fields=['role'])
        admin_user.refresh_from_db()

        assert admin_user.role == django_user_model.Role.STUDENT
        assert admin_user.is_staff is False

    def test_superuser_keeps_access_with_student_role(self, make_user, django_user_model):
        superuser = make_user(
            username='root',
            role=django_user_model.Role.STUDENT,
            is_superuser=True,
        )

        assert superuser.is_staff is True
        assert superuser.has_admin_access is True


class TestAdminPermissions:
    """Права администратора не зависят от permission-backend."""

    def test_admin_role_has_any_permission(self, admin_user):
        assert admin_user.has_perm('accounts.add_user') is True
        assert admin_user.has_perm('courses.add_course') is True
        assert admin_user.has_module_perms('accounts') is True

    def test_student_and_teacher_have_no_extra_permissions(self, student_user, teacher_user):
        assert student_user.has_perm('accounts.add_user') is False
        assert student_user.has_module_perms('accounts') is False
        assert teacher_user.has_perm('accounts.add_user') is False

    def test_inactive_admin_has_no_permissions(self, admin_user):
        admin_user.is_active = False
        admin_user.save(update_fields=['is_active'])

        assert admin_user.has_perm('accounts.add_user') is False
        assert admin_user.has_module_perms('accounts') is False


class TestAdminSiteAccess:
    """Доступ в /admin/ определяется ролью администратора."""

    def test_admin_role_can_open_admin_index(self, client, admin_user):
        client.force_login(admin_user)

        response = client.get(reverse('admin:index'))

        assert response.status_code == 200

    def test_admin_role_can_open_user_changelist(self, client, admin_user):
        client.force_login(admin_user)

        response = client.get(CHANGELIST_URL)

        assert response.status_code == 200

    def test_admin_can_open_user_change_form(self, client, admin_user, student_user):
        client.force_login(admin_user)

        response = client.get(reverse('admin:accounts_user_change', args=[student_user.pk]))

        assert response.status_code == 200

    @pytest.mark.parametrize('role_fixture', ['student_user', 'teacher_user'])
    def test_non_admin_redirected_to_admin_login(self, client, request, role_fixture):
        user = request.getfixturevalue(role_fixture)
        client.force_login(user)

        response = client.get(reverse('admin:index'))

        assert response.status_code == 302
        assert response.url == f"{reverse('admin:login')}?next={reverse('admin:index')}"

    def test_admin_can_login_through_admin_login_form(
        self, client, admin_user, user_password
    ):
        response = client.post(
            reverse('admin:login'),
            {
                'username': admin_user.username,
                'password': user_password,
                'next': reverse('admin:index'),
            },
        )

        assert response.status_code == 302
        assert response.url == reverse('admin:index')

    def test_non_admin_login_through_admin_form_is_rejected(
        self, client, student_user, user_password
    ):
        response = client.post(
            reverse('admin:login'),
            {'username': student_user.username, 'password': user_password},
        )

        assert response.status_code == 200
        assert response.context['form'].errors


class TestRoleActions:
    """Массовые действия назначения роли."""

    def test_make_teacher_assigns_role_to_students(self, client, admin_user, make_user):
        students = [make_user(username=f'student{i}') for i in range(2)]
        client.force_login(admin_user)

        response = _post_action(client, students, 'make_teacher')

        assert response.status_code == 200
        for student in students:
            student.refresh_from_db()
            assert student.role == 'teacher'

    def test_make_teacher_skips_admins_and_existing_teachers(
        self, client, admin_user, teacher_user, make_user
    ):
        student = make_user(username='student1')
        client.force_login(admin_user)

        response = _post_action(client, [student, admin_user, teacher_user], 'make_teacher')

        assert response.status_code == 200
        admin_user.refresh_from_db()
        assert admin_user.role == 'admin'
        assert 'Назначено преподавателем: 1. Пропущено: 2.' in response.content.decode()

    def test_make_teacher_reports_when_nothing_changed(self, client, admin_user, teacher_user):
        client.force_login(admin_user)

        response = _post_action(client, [teacher_user], 'make_teacher')

        assert response.status_code == 200
        assert 'Роли не изменены. Пропущено: 1.' in response.content.decode()

    def test_make_student_reverts_teacher_role(self, client, admin_user, teacher_user):
        client.force_login(admin_user)

        response = _post_action(client, [teacher_user], 'make_student')

        assert response.status_code == 200
        teacher_user.refresh_from_db()
        assert teacher_user.role == 'student'

    def test_make_student_skips_admins(self, client, admin_user):
        client.force_login(admin_user)

        response = _post_action(client, [admin_user], 'make_student')

        assert response.status_code == 200
        admin_user.refresh_from_db()
        assert admin_user.role == 'admin'

    def test_non_admin_cannot_run_actions(self, client, student_user, make_user):
        target = make_user(username='target')
        client.force_login(student_user)

        response = _post_action(client, [target], 'make_teacher', follow=False)

        assert response.status_code == 302
        assert response.url == f'{reverse("admin:login")}?next={CHANGELIST_URL}'
        target.refresh_from_db()
        assert target.role == 'student'


class TestAdminFormRestrictions:
    """Ограничения формы пользователя в админке."""

    def test_admin_role_cannot_edit_access_flags(self, client, admin_user, student_user):
        client.force_login(admin_user)

        response = client.get(reverse('admin:accounts_user_change', args=[student_user.pk]))

        form_fields = response.context['adminform'].form.fields
        assert 'is_staff' not in form_fields
        assert 'is_superuser' not in form_fields

    def test_superuser_can_edit_superuser_flag(self, client, make_user, student_user):
        superuser = make_user(
            username='root',
            role=get_user_model().Role.ADMIN,
            is_superuser=True,
        )
        client.force_login(superuser)

        response = client.get(reverse('admin:accounts_user_change', args=[student_user.pk]))

        form_fields = response.context['adminform'].form.fields
        assert 'is_superuser' in form_fields
        assert 'is_staff' not in form_fields

    def test_admin_can_create_teacher_through_admin(self, client, admin_user):
        client.force_login(admin_user)

        response = client.post(
            reverse('admin:accounts_user_add'),
            {
                'username': 'newteacher',
                'email': 'newteacher@example.com',
                'password1': 'TestPass123!',
                'password2': 'TestPass123!',
                'role': 'teacher',
            },
        )

        assert response.status_code == 302
        created = get_user_model().objects.get(username='newteacher')
        assert created.role == 'teacher'


class TestAssignRoleService:
    """Сервис смены роли отдельно от админки."""

    def test_assign_role_changes_students_and_skips_others(
        self, make_user, django_user_model
    ):
        students = [make_user(username=f'student{i}') for i in range(2)]
        teacher = make_user(username='teacher1', role=django_user_model.Role.TEACHER)
        admin = make_user(username='admin1', role=django_user_model.Role.ADMIN)

        changed, skipped = assign_role(
            [*students, teacher, admin], django_user_model.Role.TEACHER
        )

        assert (changed, skipped) == (2, 2)
        for student in students:
            student.refresh_from_db()
            assert student.role == 'teacher'
        admin.refresh_from_db()
        assert admin.role == 'admin'

    def test_assign_role_with_empty_users_does_nothing(self, django_user_model):
        assert assign_role([], django_user_model.Role.TEACHER) == (0, 0)

    def test_assign_role_rejects_unknown_role(self, student_user):
        with pytest.raises(ValueError):
            assign_role([student_user], 'director')

        student_user.refresh_from_db()
        assert student_user.role == 'student'
