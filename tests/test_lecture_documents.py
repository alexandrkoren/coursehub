"""Тесты документов лекций: валидация, загрузка, права и скачивание."""

from pathlib import Path

import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from courses.forms import LectureForm
from courses.models import (
    LECTURE_DOCUMENT_EXTENSIONS,
    LECTURE_DOCUMENT_MAX_SIZE,
    Lecture,
    lecture_document_upload_to,
    validate_lecture_document,
)

pytestmark = pytest.mark.django_db

PDF_CONTENT = b'%PDF-1.4 demo'
DOWNLOAD_LINK_TEXT = 'Скачать документ'
DOCUMENT_HELP_TEXT = (
    'Добавить pdf, md или другой текстовый файл с подробной информацией '
    'о данной лекции'
)
# Роли, которым документ доступен на чтение: студент, владелец курса,
# посторонний преподаватель и администратор.
VIEWER_FIXTURES = ['student_user', 'teacher_user', 'other_teacher', 'admin_user']


@pytest.fixture
def media_root(settings, tmp_path):
    """Изолирует загруженные файлы во временном каталоге."""
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


@pytest.fixture
def lecture_with_document(lecture, media_root):
    """Лекция с уже загруженным PDF-документом."""
    lecture.document = pdf_file()
    lecture.save()
    return lecture


@pytest.fixture
def other_teacher(make_user, django_user_model):
    """Преподаватель, не закреплённый за курсом тестовой лекции."""
    return make_user(
        username='other_teacher',
        role=django_user_model.Role.TEACHER,
    )


def pdf_file(
    name: str = 'lecture.pdf',
    content: bytes = PDF_CONTENT,
) -> SimpleUploadedFile:
    """Возвращает тестовый файл для загрузки в лекцию."""
    return SimpleUploadedFile(name, content)


def lecture_form_data(**overrides) -> dict:
    """Возвращает данные формы лекции с возможностью переопределить поля."""
    data = {'title': 'Лекция', 'content': 'Текст лекции', 'order': 1}
    data.update(overrides)
    return data


def assert_document_field_follows_title(content: str) -> None:
    """Проверяет, что в HTML формы лекции документ идёт после темы."""
    title_position = content.index('for="id_title"')
    document_position = content.index('for="id_document"')
    content_position = content.index('for="id_content"')
    order_position = content.index('for="id_order"')

    assert title_position < document_position < content_position < order_position


class TestLectureDocumentModel:
    """Поле документа лекции и безопасность пути загрузки."""

    def test_upload_to_uses_course_folder_and_basename(self, lecture):
        path = lecture_document_upload_to(lecture, '../../evil name.md')

        assert path == f'lectures/{lecture.course_id}/evil_name.md'

    def test_field_is_optional_and_validated(self):
        field = Lecture._meta.get_field('document')

        assert field.blank is True
        assert field.null is False
        assert field.upload_to is lecture_document_upload_to
        assert validate_lecture_document in field.validators

    def test_validator_rejects_empty_file(self):
        with pytest.raises(ValidationError, match='пустой'):
            validate_lecture_document(pdf_file('empty.pdf', b''))

    def test_validator_accepts_empty_value(self):
        validate_lecture_document(None)


class TestLectureDocumentForm:
    """Валидация документа в форме лекции."""

    @pytest.mark.parametrize('suffix', LECTURE_DOCUMENT_EXTENSIONS)
    def test_form_accepts_allowed_extensions(self, suffix):
        form = LectureForm(
            data=lecture_form_data(),
            files={'document': pdf_file(f'lecture{suffix}')},
        )

        assert form.is_valid(), form.errors

    def test_extension_check_is_case_insensitive(self):
        form = LectureForm(
            data=lecture_form_data(),
            files={'document': pdf_file('LECTURE.PDF')},
        )

        assert form.is_valid(), form.errors

    @pytest.mark.parametrize('suffix', ['.exe', '.zip', '.svg', '.html'])
    def test_form_rejects_forbidden_extensions(self, suffix):
        form = LectureForm(
            data=lecture_form_data(),
            files={'document': pdf_file(f'lecture{suffix}')},
        )

        assert not form.is_valid()
        assert 'document' in form.errors

    def test_form_rejects_too_large_file(self):
        form = LectureForm(
            data=lecture_form_data(),
            files={
                'document': pdf_file(
                    'big.pdf',
                    b'0' * (LECTURE_DOCUMENT_MAX_SIZE + 1),
                ),
            },
        )

        assert not form.is_valid()
        assert 'document' in form.errors

    def test_form_rejects_empty_file(self):
        form = LectureForm(
            data=lecture_form_data(),
            files={'document': pdf_file('empty.pdf', b'')},
        )

        assert not form.is_valid()
        assert 'document' in form.errors

    def test_document_is_optional(self):
        form = LectureForm(data=lecture_form_data())

        assert form.is_valid(), form.errors
        assert form.cleaned_data['document'] is None

    def test_field_label_help_text_and_accept(self):
        field = LectureForm().fields['document']

        assert field.label == 'Добавить документ'
        assert field.help_text == DOCUMENT_HELP_TEXT
        assert field.widget.attrs['accept'] == ', '.join(
            LECTURE_DOCUMENT_EXTENSIONS
        )

    def test_document_field_follows_title(self):
        """Документ запрашивается сразу после темы и до содержания."""
        assert list(LectureForm().fields) == [
            'title',
            'document',
            'content',
            'order',
        ]


class TestLectureDocumentUpload:
    """Загрузка документа через страницы лекции."""

    def test_teacher_uploads_document(
        self,
        client,
        teacher_user,
        course,
        media_root,
    ):
        client.force_login(teacher_user)

        response = client.post(
            reverse('courses:lecture_create', args=[course.pk]),
            {**lecture_form_data(), 'document': pdf_file()},
        )

        assert response.status_code == 302
        lecture = course.lectures.get(title='Лекция')
        assert lecture.document.name == f'lectures/{course.pk}/lecture.pdf'
        stored = Path(media_root) / lecture.document.name
        assert stored.read_bytes() == PDF_CONTENT

    def test_document_is_stored_inside_media_root(
        self,
        client,
        teacher_user,
        course,
        media_root,
    ):
        client.force_login(teacher_user)

        client.post(
            reverse('courses:lecture_create', args=[course.pk]),
            {
                **lecture_form_data(),
                'document': pdf_file('../../evil.md', b'# evil'),
            },
        )

        stored = Path(course.lectures.get(title='Лекция').document.name)

        assert stored.parent == Path('lectures') / str(course.pk)
        assert '..' not in stored.parts
        assert (Path(media_root) / stored).exists()

    def test_lecture_without_document_is_created(
        self,
        client,
        teacher_user,
        course,
    ):
        client.force_login(teacher_user)

        response = client.post(
            reverse('courses:lecture_create', args=[course.pk]),
            lecture_form_data(),
        )

        assert response.status_code == 302
        assert not course.lectures.get(title='Лекция').document

    def test_invalid_file_is_rejected_on_page(
        self,
        client,
        teacher_user,
        course,
        media_root,
    ):
        client.force_login(teacher_user)

        response = client.post(
            reverse('courses:lecture_create', args=[course.pk]),
            {**lecture_form_data(), 'document': pdf_file('virus.exe')},
        )

        assert response.status_code == 200
        assert not course.lectures.exists()

    def test_student_cannot_upload_document(
        self,
        client,
        student_user,
        course,
        media_root,
    ):
        client.force_login(student_user)

        response = client.post(
            reverse('courses:lecture_create', args=[course.pk]),
            {**lecture_form_data(), 'document': pdf_file()},
        )

        assert response.status_code == 403
        assert not course.lectures.exists()


class TestLectureDocumentDownload:
    """Скачивание документа лекции."""

    def test_student_downloads_document(
        self,
        client,
        student_user,
        lecture_with_document,
    ):
        client.force_login(student_user)

        response = client.get(
            reverse(
                'courses:lecture_document_download',
                args=[lecture_with_document.pk],
            )
        )

        assert response.status_code == 200
        disposition = response['Content-Disposition']
        assert disposition.startswith('attachment;')
        assert 'lecture.pdf' in disposition
        assert b''.join(response.streaming_content) == PDF_CONTENT

    def test_download_without_document_returns_404(
        self,
        client,
        student_user,
        lecture,
    ):
        client.force_login(student_user)

        response = client.get(
            reverse('courses:lecture_document_download', args=[lecture.pk])
        )

        assert response.status_code == 404

    def test_unknown_lecture_returns_404(self, client, student_user):
        client.force_login(student_user)

        response = client.get(
            reverse('courses:lecture_document_download', args=[999])
        )

        assert response.status_code == 404

    def test_anonymous_is_redirected_to_login(
        self,
        client,
        lecture_with_document,
    ):
        response = client.get(
            reverse(
                'courses:lecture_document_download',
                args=[lecture_with_document.pk],
            )
        )

        assert response.status_code == 302
        assert response.url.startswith(reverse('accounts:login'))
        assert 'next=' in response.url

    @pytest.mark.parametrize('viewer_fixture', VIEWER_FIXTURES)
    def test_any_authenticated_user_downloads_document(
        self,
        client,
        request,
        lecture_with_document,
        viewer_fixture,
    ):
        """Документ скачивает любой вошедший пользователь.

        `teacher_user` — владелец курса, `other_teacher` — преподаватель без
        отношения к курсу. Модели зачисления в проекте нет, поэтому «свой» и
        «чужой» студент неразличимы: чтение открыто любому студенту.
        """
        client.force_login(request.getfixturevalue(viewer_fixture))

        response = client.get(
            reverse(
                'courses:lecture_document_download',
                args=[lecture_with_document.pk],
            )
        )

        assert response.status_code == 200
        assert response['Content-Disposition'].startswith('attachment;')
        assert b''.join(response.streaming_content) == PDF_CONTENT

    def test_document_of_course_without_teacher_is_downloadable(
        self,
        client,
        student_user,
        course_without_teacher,
        media_root,
    ):
        """Чтение не зависит от того, кто ведёт лекции курса."""
        lecture = Lecture.objects.create(
            course=course_without_teacher,
            title='Лекция без преподавателя',
            content='Текст лекции',
            order=1,
            document=pdf_file(),
        )
        client.force_login(student_user)

        response = client.get(
            reverse('courses:lecture_document_download', args=[lecture.pk])
        )

        assert response.status_code == 200
        assert b''.join(response.streaming_content) == PDF_CONTENT


class TestLectureDocumentPermissions:
    """Управление документом отделено от доступа на чтение."""

    def test_other_teacher_cannot_replace_document(
        self,
        client,
        other_teacher,
        lecture_with_document,
        media_root,
    ):
        document_name = lecture_with_document.document.name
        client.force_login(other_teacher)

        response = client.post(
            reverse('courses:lecture_update', args=[lecture_with_document.pk]),
            {**lecture_form_data(), 'document': pdf_file('new.md', b'# new')},
        )

        assert response.status_code == 403
        lecture_with_document.refresh_from_db()
        assert lecture_with_document.document.name == document_name
        assert (Path(media_root) / document_name).exists()

    def test_student_cannot_clear_document(
        self,
        client,
        student_user,
        lecture_with_document,
        media_root,
    ):
        document_name = lecture_with_document.document.name
        client.force_login(student_user)

        response = client.post(
            reverse('courses:lecture_update', args=[lecture_with_document.pk]),
            {**lecture_form_data(), 'document-clear': 'on'},
        )

        assert response.status_code == 403
        lecture_with_document.refresh_from_db()
        assert lecture_with_document.document.name == document_name
        assert (Path(media_root) / document_name).exists()

    def test_student_downloads_but_cannot_delete_lecture(
        self,
        client,
        student_user,
        lecture_with_document,
        media_root,
    ):
        """Чтение разрешено, удаление — нет: обе проверки на сервере."""
        document_name = lecture_with_document.document.name
        client.force_login(student_user)

        download = client.get(
            reverse(
                'courses:lecture_document_download',
                args=[lecture_with_document.pk],
            )
        )
        delete = client.post(
            reverse('courses:lecture_delete', args=[lecture_with_document.pk])
        )

        assert download.status_code == 200
        assert delete.status_code == 403
        assert (Path(media_root) / document_name).exists()

    def test_admin_uploads_document_to_teachers_course(
        self,
        client,
        admin_user,
        course,
        media_root,
    ):
        """Администратор ведёт лекции любого курса, включая чужие."""
        client.force_login(admin_user)

        response = client.post(
            reverse('courses:lecture_create', args=[course.pk]),
            {**lecture_form_data(), 'document': pdf_file()},
        )

        assert response.status_code == 302
        lecture = course.lectures.get(title='Лекция')
        assert (Path(media_root) / lecture.document.name).exists()


class TestLectureDocumentLifecycle:
    """Замена, очистка и удаление документа."""

    def test_replacing_document_removes_previous_file(
        self,
        client,
        teacher_user,
        lecture_with_document,
        media_root,
    ):
        previous_path = Path(media_root) / lecture_with_document.document.name
        client.force_login(teacher_user)

        response = client.post(
            reverse('courses:lecture_update', args=[lecture_with_document.pk]),
            {**lecture_form_data(), 'document': pdf_file('new.md', b'# new')},
        )

        assert response.status_code == 302
        lecture_with_document.refresh_from_db()
        assert lecture_with_document.document.name.endswith('/new.md')
        assert not previous_path.exists()

    def test_clear_checkbox_removes_document(
        self,
        client,
        teacher_user,
        lecture_with_document,
        media_root,
    ):
        previous_path = Path(media_root) / lecture_with_document.document.name
        client.force_login(teacher_user)

        response = client.post(
            reverse('courses:lecture_update', args=[lecture_with_document.pk]),
            {**lecture_form_data(), 'document-clear': 'on'},
        )

        assert response.status_code == 302
        lecture_with_document.refresh_from_db()
        assert not lecture_with_document.document
        assert not previous_path.exists()

    def test_update_without_new_file_keeps_document(
        self,
        client,
        teacher_user,
        lecture_with_document,
        media_root,
    ):
        document_name = lecture_with_document.document.name
        client.force_login(teacher_user)

        client.post(
            reverse('courses:lecture_update', args=[lecture_with_document.pk]),
            lecture_form_data(title='Новая тема'),
        )

        lecture_with_document.refresh_from_db()
        assert lecture_with_document.title == 'Новая тема'
        assert lecture_with_document.document.name == document_name
        assert (Path(media_root) / document_name).exists()

    def test_deleting_lecture_removes_document(
        self,
        client,
        teacher_user,
        lecture_with_document,
        media_root,
    ):
        document_path = Path(media_root) / lecture_with_document.document.name
        client.force_login(teacher_user)

        response = client.post(
            reverse('courses:lecture_delete', args=[lecture_with_document.pk])
        )

        assert response.status_code == 302
        assert not document_path.exists()


class TestLectureDocumentPages:
    """Ссылка на скачивание и поле загрузки на страницах."""

    def test_detail_page_shows_download_link(
        self,
        client,
        student_user,
        lecture_with_document,
    ):
        client.force_login(student_user)

        content = client.get(
            lecture_with_document.course.get_absolute_url()
        ).content.decode()

        assert (
            reverse(
                'courses:lecture_document_download',
                args=[lecture_with_document.pk],
            )
            in content
        )
        assert DOWNLOAD_LINK_TEXT in content

    @pytest.mark.parametrize('viewer_fixture', VIEWER_FIXTURES)
    def test_download_link_is_visible_to_every_role(
        self,
        client,
        request,
        lecture_with_document,
        viewer_fixture,
    ):
        """Ссылка на документ есть у всех ролей и не раскрывает путь к файлу."""
        client.force_login(request.getfixturevalue(viewer_fixture))
        document_name = Path(lecture_with_document.document.name).name

        content = client.get(
            lecture_with_document.course.get_absolute_url()
        ).content.decode()

        assert DOWNLOAD_LINK_TEXT in content
        assert (
            reverse(
                'courses:lecture_document_download',
                args=[lecture_with_document.pk],
            )
            in content
        )
        assert 'media/' not in content
        assert document_name not in content

    def test_detail_page_hides_link_without_document(
        self,
        client,
        student_user,
        lecture,
    ):
        client.force_login(student_user)

        content = client.get(lecture.course.get_absolute_url()).content.decode()

        assert DOWNLOAD_LINK_TEXT not in content

    def test_lecture_form_is_multipart_with_hint(
        self,
        client,
        teacher_user,
        course,
    ):
        client.force_login(teacher_user)

        content = client.get(
            reverse('courses:lecture_create', args=[course.pk])
        ).content.decode()

        assert 'multipart/form-data' in content
        assert 'Добавить документ' in content
        assert DOCUMENT_HELP_TEXT in content

    def test_existing_document_has_russian_widget_labels(
        self,
        client,
        teacher_user,
        lecture_with_document,
    ):
        client.force_login(teacher_user)

        content = client.get(
            reverse('courses:lecture_update', args=[lecture_with_document.pk])
        ).content.decode()

        assert 'Текущий документ:' in content
        assert 'Заменить документ:' in content
        assert 'Удалить документ' in content

    def test_create_form_shows_document_right_after_title(
        self,
        client,
        teacher_user,
        course,
    ):
        """На странице создания лекции документ идёт сразу после темы."""
        client.force_login(teacher_user)

        content = client.get(
            reverse('courses:lecture_create', args=[course.pk])
        ).content.decode()

        assert_document_field_follows_title(content)

    def test_update_form_shows_document_right_after_title(
        self,
        client,
        teacher_user,
        lecture_with_document,
    ):
        """На странице редактирования лекции порядок полей сохраняется."""
        client.force_login(teacher_user)

        content = client.get(
            reverse('courses:lecture_update', args=[lecture_with_document.pk])
        ).content.decode()

        assert_document_field_follows_title(content)
