"""Тесты приложения courses: модели, формы, доступ и работа с лекциями."""

import pytest
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from accounts.models import User
from courses.forms import CourseForm
from courses.models import Course, Lecture
from courses.services import (
    can_manage_course,
    can_manage_lectures,
    can_view_course,
    create_lecture,
    delete_lecture,
    update_lecture,
)

pytestmark = pytest.mark.django_db


class TestCourseModel:
    """Модель курса, её связи и порядок вывода."""

    def test_str_and_absolute_url(self, course):
        assert str(course) == 'Основы Python'
        assert course.get_absolute_url() == reverse(
            'courses:detail', args=[course.pk]
        )

    def test_courses_are_ordered_by_title(self, course_factory):
        course_factory(title='Бета')
        course_factory(title='Альфа')

        titles = [course.title for course in Course.objects.all()]

        assert titles == ['Альфа', 'Бета']

    def test_teacher_deletion_keeps_course(self, course, teacher_user):
        course_pk = course.pk

        teacher_user.delete()

        course = Course.objects.get(pk=course_pk)
        assert course.teacher is None

    def test_course_deletion_removes_lectures(self, course, lecture):
        lecture_pk = lecture.pk

        course.delete()

        assert not Lecture.objects.filter(pk=lecture_pk).exists()

    def test_lectures_are_ordered(self, course, lecture):
        first = Lecture.objects.create(
            course=course, title='Первая', content='Текст', order=0
        )
        last = Lecture.objects.create(
            course=course, title='Последняя', content='Текст', order=2
        )

        assert list(course.lectures.all()) == [first, lecture, last]

    def test_clean_rejects_student_as_teacher(self, student_user):
        course = Course(title='Курс', teacher=student_user)

        with pytest.raises(ValidationError) as error:
            course.full_clean()

        assert 'teacher' in error.value.message_dict

    def test_clean_accepts_teacher_and_empty_teacher(self, course):
        course.full_clean()

        Course(title='Без преподавателя').full_clean()

    def test_teacher_field_limits_choices_to_teachers(self):
        limit = Course._meta.get_field('teacher').remote_field.limit_choices_to

        assert limit == {'role': User.Role.TEACHER}


class TestCourseForm:
    """Валидация формы курса."""

    def test_teacher_choices_limited_to_teachers(self, teacher_user):
        form = CourseForm()

        assert list(form.fields['teacher'].queryset) == [teacher_user]

    def test_student_cannot_be_selected_as_teacher(self, student_user):
        form = CourseForm(
            data={'title': 'Курс', 'description': '', 'teacher': student_user.pk}
        )

        assert not form.is_valid()
        assert 'teacher' in form.errors

    def test_course_can_be_created_without_teacher(self, teacher_user):
        form = CourseForm(
            data={'title': 'Новый курс', 'description': '', 'teacher': ''}
        )

        assert form.is_valid(), form.errors
        assert form.save().teacher is None

    def test_title_is_required(self, teacher_user):
        form = CourseForm(data={'title': '   ', 'description': '', 'teacher': ''})

        assert not form.is_valid()
        assert 'title' in form.errors


class TestCoursePages:
    """Просмотр списка курсов и страницы курса."""

    def test_index_available_for_all_roles(
        self,
        client,
        course,
        student_user,
        teacher_user,
        admin_user,
    ):
        for user in (student_user, teacher_user, admin_user):
            client.force_login(user)

            response = client.get(reverse('courses:index'))

            assert response.status_code == 200
            assert 'Основы Python' in response.content.decode()

    def test_index_shows_brief_information(
        self,
        client,
        student_user,
        course,
        lecture,
        course_without_teacher,
    ):
        client.force_login(student_user)

        content = client.get(reverse('courses:index')).content.decode()

        assert 'Преподаватель: teacher' in content
        assert 'Преподаватель не назначен' in content
        assert 'Лекций: 1' in content

    def test_detail_shows_lectures(self, client, student_user, course, lecture):
        client.force_login(student_user)

        response = client.get(course.get_absolute_url())

        assert response.status_code == 200
        assert lecture.title in response.content.decode()

    def test_anonymous_redirected_to_login(self, client, course):
        login_url = reverse('accounts:login')

        index_response = client.get(reverse('courses:index'))
        detail_response = client.get(course.get_absolute_url())

        assert index_response.status_code == 302
        assert index_response.url.startswith(login_url)
        assert detail_response.status_code == 302
        assert 'next=' in detail_response.url

    def test_student_sees_no_management_links(self, client, student_user, course):
        client.force_login(student_user)

        content = client.get(course.get_absolute_url()).content.decode()

        assert reverse('courses:update', args=[course.pk]) not in content
        assert reverse('courses:lecture_create', args=[course.pk]) not in content

    def test_teacher_sees_lecture_links_only(self, client, teacher_user, course):
        client.force_login(teacher_user)

        content = client.get(course.get_absolute_url()).content.decode()

        assert reverse('courses:update', args=[course.pk]) not in content
        assert reverse('courses:lecture_create', args=[course.pk]) in content

    def test_admin_sees_all_management_links(self, client, admin_user, course):
        client.force_login(admin_user)

        content = client.get(course.get_absolute_url()).content.decode()

        assert reverse('courses:update', args=[course.pk]) in content
        assert reverse('courses:lecture_create', args=[course.pk]) in content


class TestCourseCrud:
    """Управление курсами доступно только администратору."""

    def test_admin_creates_course(self, client, admin_user, teacher_user):
        client.force_login(admin_user)

        response = client.post(
            reverse('courses:create'),
            {
                'title': 'Новый курс',
                'description': 'Описание',
                'teacher': teacher_user.pk,
            },
            follow=True,
        )

        assert response.status_code == 200
        assert 'Курс создан.' in response.content.decode()
        created = Course.objects.get(title='Новый курс')
        assert created.teacher == teacher_user

    def test_admin_updates_course(self, client, admin_user, course):
        client.force_login(admin_user)

        response = client.post(
            reverse('courses:update', args=[course.pk]),
            {'title': 'Обновлённый курс', 'description': '', 'teacher': ''},
        )

        assert response.status_code == 302
        course.refresh_from_db()
        assert course.title == 'Обновлённый курс'
        assert course.teacher is None

    def test_admin_deletes_course(self, client, admin_user, course):
        client.force_login(admin_user)
        course_pk = course.pk

        response = client.post(reverse('courses:delete', args=[course_pk]))

        assert response.status_code == 302
        assert not Course.objects.filter(pk=course_pk).exists()

    def test_delete_page_does_not_delete_course(self, client, admin_user, course):
        client.force_login(admin_user)

        response = client.get(reverse('courses:delete', args=[course.pk]))

        assert response.status_code == 200
        assert Course.objects.filter(pk=course.pk).exists()

    @pytest.mark.parametrize('role', [User.Role.TEACHER, User.Role.STUDENT])
    def test_non_admin_cannot_open_course_forms(
        self,
        client,
        make_user,
        role,
        course,
    ):
        client.force_login(make_user(username=f'{role}_viewer', role=role))
        urls = (
            reverse('courses:create'),
            reverse('courses:update', args=[course.pk]),
            reverse('courses:delete', args=[course.pk]),
        )

        assert [client.get(url).status_code for url in urls] == [403, 403, 403]

    @pytest.mark.parametrize('role', [User.Role.TEACHER, User.Role.STUDENT])
    def test_non_admin_cannot_change_courses(
        self,
        client,
        make_user,
        role,
        course,
    ):
        client.force_login(make_user(username=f'{role}_hacker', role=role))
        course_pk = course.pk

        created = client.post(
            reverse('courses:create'),
            {'title': 'Чужой курс', 'description': '', 'teacher': ''},
        )
        updated = client.post(
            reverse('courses:update', args=[course_pk]),
            {'title': 'Взлом', 'description': '', 'teacher': ''},
        )
        deleted = client.post(reverse('courses:delete', args=[course_pk]))

        assert (created.status_code, updated.status_code, deleted.status_code) == (
            403,
            403,
            403,
        )
        course.refresh_from_db()
        assert course.title == 'Основы Python'
        assert Course.objects.count() == 1

class TestLectureManagement:
    """Правила добавления, правки и удаления лекций."""

    def test_teacher_of_course_creates_lecture(self, client, teacher_user, course):
        client.force_login(teacher_user)

        response = client.post(
            reverse('courses:lecture_create', args=[course.pk]),
            {'title': 'Новая лекция', 'content': 'Текст', 'order': 2},
        )

        assert response.status_code == 302
        assert course.lectures.filter(title='Новая лекция').exists()

    def test_other_teacher_cannot_create_lecture(self, client, make_user, course):
        other_teacher = make_user(username='other', role=User.Role.TEACHER)
        client.force_login(other_teacher)

        response = client.post(
            reverse('courses:lecture_create', args=[course.pk]),
            {'title': 'Чужая лекция', 'content': 'Текст', 'order': 1},
        )

        assert response.status_code == 403
        assert not course.lectures.exists()

    def test_teacher_without_assignment_cannot_create_lecture(
        self,
        client,
        teacher_user,
        course_without_teacher,
    ):
        client.force_login(teacher_user)

        response = client.post(
            reverse('courses:lecture_create', args=[course_without_teacher.pk]),
            {'title': 'Лекция', 'content': 'Текст', 'order': 1},
        )

        assert response.status_code == 403
        assert not course_without_teacher.lectures.exists()

    def test_admin_creates_lecture_in_course_without_teacher(
        self,
        client,
        admin_user,
        course_without_teacher,
    ):
        client.force_login(admin_user)

        response = client.post(
            reverse('courses:lecture_create', args=[course_without_teacher.pk]),
            {'title': 'Лекция админа', 'content': 'Текст', 'order': 1},
        )

        assert response.status_code == 302
        assert course_without_teacher.lectures.filter(
            title='Лекция админа'
        ).exists()

    def test_student_cannot_create_lecture(self, client, student_user, course):
        client.force_login(student_user)

        response = client.post(
            reverse('courses:lecture_create', args=[course.pk]),
            {'title': 'Лекция', 'content': 'Текст', 'order': 1},
        )

        assert response.status_code == 403
        assert not course.lectures.exists()

    def test_teacher_updates_own_lecture(self, client, teacher_user, lecture):
        client.force_login(teacher_user)

        response = client.post(
            reverse('courses:lecture_update', args=[lecture.pk]),
            {'title': 'Обновлённая тема', 'content': 'Новый текст', 'order': 5},
        )

        assert response.status_code == 302
        lecture.refresh_from_db()
        assert (lecture.title, lecture.order) == ('Обновлённая тема', 5)

    def test_other_teacher_cannot_change_lecture(
        self,
        client,
        make_user,
        lecture,
    ):
        stranger = make_user(username='stranger', role=User.Role.TEACHER)
        client.force_login(stranger)
        lecture_pk = lecture.pk

        updated = client.post(
            reverse('courses:lecture_update', args=[lecture_pk]),
            {'title': 'Взлом', 'content': 'Текст', 'order': 1},
        )
        deleted = client.post(reverse('courses:lecture_delete', args=[lecture_pk]))

        assert (updated.status_code, deleted.status_code) == (403, 403)
        lecture.refresh_from_db()
        assert lecture.title == 'Введение'

    def test_student_cannot_delete_lecture(self, client, student_user, lecture):
        client.force_login(student_user)
        lecture_pk = lecture.pk

        response = client.post(reverse('courses:lecture_delete', args=[lecture_pk]))

        assert response.status_code == 403
        assert Lecture.objects.filter(pk=lecture_pk).exists()

    def test_admin_deletes_any_lecture(self, client, admin_user, lecture):
        client.force_login(admin_user)
        lecture_pk = lecture.pk

        response = client.post(reverse('courses:lecture_delete', args=[lecture_pk]))

        assert response.status_code == 302
        assert not Lecture.objects.filter(pk=lecture_pk).exists()


class TestCourseServices:
    """Сервисы курсов и лекций отдельно от представлений."""

    def test_can_manage_course(
        self,
        course,
        admin_user,
        teacher_user,
        student_user,
    ):
        assert can_manage_course(admin_user, course) is True
        assert can_manage_course(teacher_user, course) is False
        assert can_manage_course(student_user, course) is False
        assert can_manage_course(AnonymousUser(), course) is False

    def test_can_view_course(self, course, student_user):
        assert can_view_course(student_user, course) is True
        assert can_view_course(AnonymousUser(), course) is False

    def test_can_manage_lectures(
        self,
        course,
        course_without_teacher,
        admin_user,
        teacher_user,
        student_user,
    ):
        assert can_manage_lectures(admin_user, course) is True
        assert can_manage_lectures(admin_user, course_without_teacher) is True
        assert can_manage_lectures(teacher_user, course) is True
        assert can_manage_lectures(teacher_user, course_without_teacher) is False
        assert can_manage_lectures(student_user, course) is False
        assert can_manage_lectures(AnonymousUser(), course) is False

    def test_create_lecture_requires_permissions(self, course, student_user):
        with pytest.raises(PermissionDenied):
            create_lecture(student_user, course, title='Лекция', content='Текст')

        assert not course.lectures.exists()

    def test_create_lecture_by_course_teacher(self, course, teacher_user):
        lecture = create_lecture(
            teacher_user,
            course,
            title='Лекция',
            content='Текст',
            order=3,
        )

        assert lecture.course == course
        assert course.lectures.filter(pk=lecture.pk).exists()

    def test_update_and_delete_lecture_check_permissions(
        self,
        lecture,
        student_user,
    ):
        with pytest.raises(PermissionDenied):
            update_lecture(student_user, lecture, title='Взлом', content='Текст')
        with pytest.raises(PermissionDenied):
            delete_lecture(student_user, lecture)

        lecture.refresh_from_db()
        assert lecture.title == 'Введение'

    def test_update_and_delete_lecture_by_teacher(self, lecture, teacher_user):
        update_lecture(teacher_user, lecture, title='Тема', content='Текст', order=2)
        lecture.refresh_from_db()
        assert (lecture.title, lecture.order) == ('Тема', 2)

        delete_lecture(teacher_user, lecture)
        assert not Lecture.objects.filter(pk=lecture.pk).exists()
