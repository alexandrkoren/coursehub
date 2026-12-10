"""Тесты генерации содержания лекции через live-модель.

Все тесты изолированы от сети: единственная точка выхода в сеть
`courses.ai._request_completion` подменяется, а реальный `.env` не читается.
"""

from pathlib import Path
import urllib.error

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from courses import ai
from courses.models import LECTURE_DOCUMENT_MAX_SIZE, Lecture

pytestmark = pytest.mark.django_db

GENERATE_URL_NAME = 'courses:lecture_generate_content'
BUTTON_ID = 'id-generate-content'
HINT_TEXT = 'Генерация из PDF недоступна'
MOCK_CONTENT = 'Сгенерированный конспект лекции.'
ENV = {
    'TRAINING_BASE_URL': 'https://model.invalid/v1',
    'TRAINING_MODEL': 'test-model',
    'TRAINING_API_KEY': 'test-key',
}
EDITOR_FIXTURES = ['teacher_user', 'admin_user']
FORBIDDEN_FIXTURES = ['student_user', 'other_teacher']


@pytest.fixture
def media_root(settings, tmp_path):
    """Изолирует загруженные файлы во временном каталоге."""
    settings.MEDIA_ROOT = tmp_path
    return tmp_path


@pytest.fixture
def other_teacher(make_user, django_user_model):
    """Преподаватель, не закреплённый за курсом тестовой лекции."""
    return make_user(
        username='other_teacher',
        role=django_user_model.Role.TEACHER,
    )


@pytest.fixture
def lecture_with_stored_document(lecture, media_root):
    """Лекция с уже сохранённым текстовым документом."""
    lecture.document = text_file('stored.md', b'# Material lekcii')
    lecture.save()
    return lecture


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

    def _request_completion(payload, *, api_key, base_url):
        calls.append(
            {'payload': payload, 'api_key': api_key, 'base_url': base_url}
        )
        return {'choices': [{'message': {'content': MOCK_CONTENT}}]}

    monkeypatch.setattr(ai, '_request_completion', _request_completion)
    return calls


def text_file(name: str = 'lecture.md', content: bytes = b'# Lekciya') -> SimpleUploadedFile:
    """Возвращает тестовый текстовый документ для загрузки."""
    return SimpleUploadedFile(name, content)


def generate_url() -> str:
    """Возвращает адрес эндпоинта генерации."""
    return reverse(GENERATE_URL_NAME)


def form_payload(course, **overrides) -> dict:
    """Возвращает данные запроса генерации с переопределением полей."""
    data = {'course_pk': str(course.pk)}
    data.update(overrides)
    return data


class TestAiSettings:
    """Чтение параметров подключения к модели и разбор `.env`."""

    def test_read_env_file_parses_values(self, tmp_path):
        env_file = tmp_path / '.env'
        env_file.write_text(
            '# комментарий\n'
            '\n'
            'TRAINING_MODEL = "model-x"\n'
            'TRAINING_BASE_URL=https://x/v1\n'
            'строка без равенства\n',
            encoding='utf-8',
        )

        assert ai._read_env_file(env_file) == {
            'TRAINING_MODEL': 'model-x',
            'TRAINING_BASE_URL': 'https://x/v1',
        }

    def test_read_env_file_returns_empty_for_missing_file(self, tmp_path):
        assert ai._read_env_file(tmp_path / 'absent.env') == {}

    def test_environment_variables_win_over_env_file(self, monkeypatch, tmp_path):
        env_file = tmp_path / '.env'
        env_file.write_text('TRAINING_API_KEY=file-key\n', encoding='utf-8')
        monkeypatch.setattr(ai, '_env_file_path', lambda: env_file)
        monkeypatch.setenv('TRAINING_BASE_URL', ENV['TRAINING_BASE_URL'])
        monkeypatch.setenv('TRAINING_MODEL', ENV['TRAINING_MODEL'])
        monkeypatch.setenv('TRAINING_API_KEY', 'env-key')

        assert ai._ai_settings() == (
            ENV['TRAINING_BASE_URL'],
            ENV['TRAINING_MODEL'],
            'env-key',
        )

    def test_missing_values_raise_not_configured(self, ai_env_without_values):
        with pytest.raises(ai.AiNotConfiguredError):
            ai._ai_settings()

    @pytest.mark.parametrize(
        'base_url',
        ['https://x/v1', 'https://x/v1/'],
    )
    def test_completion_url_is_built_from_base_url(self, base_url):
        assert ai._completion_url(base_url) == 'https://x/v1/chat/completions'


class TestDocumentTextExtraction:
    """Отбор документов и подготовка текста для модели."""

    @pytest.mark.parametrize('suffix', ai.AI_SUPPORTED_EXTENSIONS)
    def test_supported_extensions(self, suffix):
        assert ai.is_text_document_supported(f'lecture{suffix}')

    @pytest.mark.parametrize(
        'name',
        ['lecture.pdf', 'lecture.PDF', 'lecture.exe', 'lecture', ''],
    )
    def test_unsupported_extensions(self, name):
        assert not ai.is_text_document_supported(name)

    def test_pdf_is_rejected_with_text_only_message(self):
        with pytest.raises(ai.AiUnsupportedDocumentError, match='только для .md'):
            ai.extract_document_text(text_file('lecture.pdf'), 'lecture.pdf')

    def test_text_is_truncated_to_limit(self):
        text = ai.extract_document_text(
            text_file('big.md', b'a' * (ai.AI_MAX_INPUT_CHARS + 50)),
            'big.md',
        )

        assert len(text) == ai.AI_MAX_INPUT_CHARS

    def test_binary_content_is_rejected(self):
        with pytest.raises(ai.AiUnsupportedDocumentError):
            ai.extract_document_text(text_file('bin.md', b'a\x00b'), 'bin.md')

    def test_blank_document_is_rejected(self):
        with pytest.raises(ai.AiUnsupportedDocumentError):
            ai.extract_document_text(text_file('blank.md', b'   \n'), 'blank.md')


class TestModelCall:
    """Обращение к модели: разбор ответа и сбои сети."""

    def test_network_error_becomes_generation_error(self, monkeypatch, ai_env):
        def _urlopen(*args, **kwargs):
            raise urllib.error.URLError('нет сети')

        monkeypatch.setattr(ai.urllib.request, 'urlopen', _urlopen)

        with pytest.raises(ai.AiGenerationError):
            ai.generate_lecture_content(text_file(), 'lecture.md')

    def test_unexpected_response_is_rejected(self, monkeypatch, ai_env):
        monkeypatch.setattr(ai, '_request_completion', lambda *args, **kwargs: {})

        with pytest.raises(ai.AiGenerationError):
            ai.generate_lecture_content(text_file(), 'lecture.md')

    def test_blank_answer_is_rejected(self, monkeypatch, ai_env):
        monkeypatch.setattr(
            ai,
            '_request_completion',
            lambda *args, **kwargs: {'choices': [{'message': {'content': ' '}}]},
        )

        with pytest.raises(ai.AiGenerationError):
            ai.generate_lecture_content(text_file(), 'lecture.md')

    def test_request_carries_document_text_and_model(self, ai_env, fake_model):
        content = ai.generate_lecture_content(
            text_file('lecture.md', b'Material X'),
            'lecture.md',
        )

        assert content == MOCK_CONTENT
        assert fake_model[0]['payload']['model'] == ENV['TRAINING_MODEL']
        assert fake_model[0]['payload']['messages'][-1]['content'] == 'Material X'
        assert fake_model[0]['api_key'] == ENV['TRAINING_API_KEY']


class TestGenerateButtonMarkup:
    """Кнопка «Сгенерировать» на страницах лекции."""

    @pytest.fixture
    def create_page(self, client, teacher_user, course) -> str:
        client.force_login(teacher_user)
        return client.get(
            reverse('courses:lecture_create', args=[course.pk])
        ).content.decode()

    def test_button_starts_disabled_with_hint(self, create_page):
        assert f'id="{BUTTON_ID}"' in create_page
        assert 'disabled' in create_page
        assert HINT_TEXT in create_page
        assert generate_url() in create_page

    def test_button_data_matches_project_constants(self, create_page):
        extensions = ','.join(ai.AI_SUPPORTED_EXTENSIONS)

        assert f'data-supported-extensions="{extensions}"' in create_page
        assert f'data-max-size="{LECTURE_DOCUMENT_MAX_SIZE}"' in create_page
        assert '.pdf' not in extensions
        assert 'data-lecture-pk' not in create_page

    def test_update_page_exposes_stored_document(
        self,
        client,
        teacher_user,
        lecture_with_stored_document,
    ):
        client.force_login(teacher_user)

        content = client.get(
            reverse('courses:lecture_update', args=[lecture_with_stored_document.pk])
        ).content.decode()

        assert f'data-lecture-pk="{lecture_with_stored_document.pk}"' in content
        assert (
            f'data-document-name="{lecture_with_stored_document.document.name}"'
            in content
        )


class TestGenerateEndpointPermissions:
    """Права на обращение к генерации."""

    def test_anonymous_is_redirected_to_login(self, client, course):
        response = client.post(
            generate_url(),
            form_payload(course, document=text_file()),
        )

        assert response.status_code == 302
        assert reverse('accounts:login') in response.url
        assert 'next=' in response.url

    @pytest.mark.parametrize('viewer_fixture', FORBIDDEN_FIXTURES)
    def test_foreign_roles_are_forbidden(
        self,
        client,
        request,
        course,
        viewer_fixture,
    ):
        client.force_login(request.getfixturevalue(viewer_fixture))

        response = client.post(
            generate_url(),
            form_payload(course, document=text_file()),
        )

        assert response.status_code == 403

    @pytest.mark.parametrize('viewer_fixture', EDITOR_FIXTURES)
    def test_editors_generate_content(
        self,
        client,
        request,
        course,
        viewer_fixture,
        ai_env,
        fake_model,
    ):
        client.force_login(request.getfixturevalue(viewer_fixture))

        response = client.post(
            generate_url(),
            form_payload(course, document=text_file()),
        )

        assert response.status_code == 200
        assert response.json() == {'content': MOCK_CONTENT}


class TestGenerateEndpointValidation:
    """Проверки запроса до обращения к модели."""

    @pytest.fixture
    def teacher_client(self, client, teacher_user):
        client.force_login(teacher_user)
        return client

    def test_course_is_required(self, teacher_client):
        response = teacher_client.post(generate_url(), {'document': text_file()})

        assert response.status_code == 400
        assert 'курс' in response.json()['error'].lower()

    def test_missing_document_is_reported(self, teacher_client, course):
        response = teacher_client.post(generate_url(), form_payload(course))

        assert response.status_code == 400
        assert 'документ' in response.json()['error'].lower()

    def test_pdf_is_rejected(self, teacher_client, course, ai_env):
        response = teacher_client.post(
            generate_url(),
            form_payload(course, document=text_file('lecture.pdf')),
        )

        assert response.status_code == 400
        assert response.json()['error'] == ai.AI_TEXT_ONLY_ERROR

    def test_forbidden_extension_is_rejected(self, teacher_client, course):
        response = teacher_client.post(
            generate_url(),
            form_payload(course, document=text_file('virus.exe')),
        )

        assert response.status_code == 400
        assert 'pdf, md' in response.json()['error']

    def test_empty_file_is_rejected(self, teacher_client, course):
        response = teacher_client.post(
            generate_url(),
            form_payload(course, document=text_file('empty.md', b'')),
        )

        assert response.status_code == 400
        assert 'пустой' in response.json()['error'].lower()

    def test_oversized_file_is_rejected(self, teacher_client, course):
        oversized = text_file('big.md', b'a' * (LECTURE_DOCUMENT_MAX_SIZE + 1))

        response = teacher_client.post(
            generate_url(),
            form_payload(course, document=oversized),
        )

        assert response.status_code == 400
        assert 'МБ' in response.json()['error']

    def test_lecture_of_another_course_is_not_found(
        self,
        teacher_client,
        course,
        course_factory,
    ):
        foreign_course = course_factory(title='Чужой курс', teacher=None)
        foreign_lecture = Lecture.objects.create(
            course=foreign_course,
            title='Чужая лекция',
            content='Текст',
        )

        response = teacher_client.post(
            generate_url(),
            form_payload(course, lecture_pk=str(foreign_lecture.pk)),
        )

        assert response.status_code == 404

    def test_get_is_not_allowed(self, teacher_client):
        assert teacher_client.get(generate_url()).status_code == 405


class TestGenerateEndpointResult:
    """Успешная генерация и сбои без утечки секретов."""

    @pytest.fixture
    def teacher_client(self, client, teacher_user):
        client.force_login(teacher_user)
        return client

    def test_content_is_returned_without_secrets(
        self,
        teacher_client,
        course,
        ai_env,
        fake_model,
    ):
        response = teacher_client.post(
            generate_url(),
            form_payload(course, document=text_file('lecture.md', b'Material X')),
        )
        body = response.content.decode()

        assert response.status_code == 200
        assert response.json() == {'content': MOCK_CONTENT}
        assert fake_model[0]['payload']['messages'][-1]['content'] == 'Material X'
        assert ENV['TRAINING_API_KEY'] not in body
        assert 'model.invalid' not in body
        assert 'Bearer' not in body

    def test_stored_document_is_used_without_upload(
        self,
        teacher_client,
        lecture_with_stored_document,
        ai_env,
        fake_model,
    ):
        lecture = lecture_with_stored_document

        response = teacher_client.post(
            generate_url(),
            form_payload(lecture.course, lecture_pk=str(lecture.pk)),
        )

        assert response.status_code == 200
        assert (
            fake_model[0]['payload']['messages'][-1]['content']
            == '# Material lekcii'
        )

    def test_generation_keeps_files_and_lecture_untouched(
        self,
        teacher_client,
        lecture,
        media_root,
        ai_env,
        fake_model,
    ):
        stored_files = sorted(path.name for path in Path(media_root).rglob('*'))

        response = teacher_client.post(
            generate_url(),
            form_payload(lecture.course, document=text_file()),
        )

        assert response.status_code == 200
        lecture.refresh_from_db()
        assert lecture.document == ''
        assert sorted(path.name for path in Path(media_root).rglob('*')) == stored_files

    def test_model_failure_returns_safe_error(
        self,
        teacher_client,
        course,
        ai_env,
        monkeypatch,
    ):
        def _request_completion(*args, **kwargs):
            raise ai.AiGenerationError(ai.AI_UNAVAILABLE_ERROR)

        monkeypatch.setattr(ai, '_request_completion', _request_completion)

        response = teacher_client.post(
            generate_url(),
            form_payload(course, document=text_file()),
        )
        body = response.content.decode()

        assert response.status_code == 502
        assert response.json() == {'error': ai.AI_UNAVAILABLE_ERROR}
        assert ENV['TRAINING_API_KEY'] not in body
        assert 'model.invalid' not in body

    def test_not_configured_returns_503(
        self,
        teacher_client,
        course,
        ai_env_without_values,
    ):
        response = teacher_client.post(
            generate_url(),
            form_payload(course, document=text_file()),
        )

        assert response.status_code == 503
        assert response.json() == {'error': ai.AI_NOT_CONFIGURED_ERROR}
