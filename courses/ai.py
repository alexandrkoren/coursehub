"""Генерация содержания лекции по документу через live-модель.

Модуль изолирует всё, что связано с внешним ИИ: чтение параметров подключения
из `.env`, извлечение текста из загруженного документа и HTTP-запрос к модели.
Ключ используется только здесь и не попадает в шаблоны, ответы и логи.

Генерация поддерживает только текстовые форматы: разобрать PDF без отдельной
библиотеки нельзя, а новые зависимости в проекте не приветствуются, поэтому
для PDF кнопка генерации остаётся недоступной (см. README).
"""

import json
import logging
import os
import urllib.error
import urllib.request
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

AI_SUPPORTED_EXTENSIONS: tuple[str, ...] = ('.md', '.markdown', '.txt', '.rst')
AI_TEXT_ONLY_ERROR = (
    'Генерация поддерживается только для .md, .markdown, .txt и .rst.'
)
AI_EMPTY_TEXT_ERROR = 'Документ пустой или не содержит читаемого текста.'
AI_NOT_CONFIGURED_ERROR = 'ИИ-генерация не настроена.'
AI_UNAVAILABLE_ERROR = 'Не удалось получить ответ от модели. Попробуйте позже.'

# Ограничения запроса: обрезаем вход, чтобы не отправлять в модель мегабайты
# текста, и просим умеренный по размеру конспект.
AI_MAX_INPUT_CHARS = 20_000
AI_MAX_OUTPUT_TOKENS = 1200
AI_REQUEST_TIMEOUT = 60

_ENV_FILE_NAME = '.env'
_ENV_BASE_URL = 'TRAINING_BASE_URL'
_ENV_MODEL = 'TRAINING_MODEL'
_ENV_API_KEY = 'TRAINING_API_KEY'
_COMPLETION_PATH = 'chat/completions'
_SYSTEM_PROMPT = (
    'Ты преподаватель вуза. По присланному материалу лекции составь подробный '
    'конспект на русском языке: определения, ключевые идеи, примеры и выводы. '
    'Верни только текст конспекта, без пояснений и без обрамляющей разметки.'
)


class AiNotConfiguredError(RuntimeError):
    """Параметры подключения к модели не заданы."""


class AiGenerationError(RuntimeError):
    """Модель недоступна или вернула непригодный ответ."""


class AiUnsupportedDocumentError(ValueError):
    """Документ нельзя отправить в модель: формат или отсутствие текста."""


def _env_file_path() -> Path:
    """Возвращает путь к файлу `.env` в корне проекта.

    Тесты подменяют эту функцию, чтобы не зависеть от реального `.env`.
    """
    return Path(settings.BASE_DIR) / _ENV_FILE_NAME


def _read_env_file(path: Path) -> dict[str, str]:
    """Читает простой `.env` без внешних библиотек.

    Поддерживаются строки `KEY=VALUE`, комментарии `#` и пустые строки,
    обрамляющие кавычки снимаются. Ошибки чтения не считаются фатальными:
    тогда параметры берутся только из окружения.
    """
    try:
        raw = path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError):
        return {}

    values: dict[str, str] = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        name, _, value = line.partition('=')
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
            value = value[1:-1]
        values[name.strip()] = value
    return values


def _ai_settings() -> tuple[str, str, str]:
    """Возвращает базовый URL, модель и ключ доступа.

    Приоритет у переменных окружения, затем у значений из `.env`. Если хотя бы
    одно значение пустое, генерация считается ненастроенной.
    """
    env_values = _read_env_file(_env_file_path())

    def resolve(name: str) -> str:
        return (os.environ.get(name) or env_values.get(name, '')).strip()

    base_url = resolve(_ENV_BASE_URL)
    model = resolve(_ENV_MODEL)
    api_key = resolve(_ENV_API_KEY)
    if not base_url or not model or not api_key:
        raise AiNotConfiguredError(AI_NOT_CONFIGURED_ERROR)
    return base_url, model, api_key


def is_text_document_supported(filename: str) -> bool:
    """Проверяет, что документ можно отправить в модель."""
    return Path(filename or '').suffix.lower() in AI_SUPPORTED_EXTENSIONS


def extract_document_text(file_obj, filename: str) -> str:
    """Возвращает текст документа для отправки в модель.

    Читает только текстовые форматы из белого списка, отбрасывает двоичное
    содержимое и обрезает текст до `AI_MAX_INPUT_CHARS`.
    """
    if not is_text_document_supported(filename):
        raise AiUnsupportedDocumentError(AI_TEXT_ONLY_ERROR)
    try:
        file_obj.seek(0)
    except (AttributeError, ValueError):
        pass
    raw = file_obj.read()
    if isinstance(raw, str):
        raw = raw.encode('utf-8', errors='replace')
    if b'\x00' in raw:
        raise AiUnsupportedDocumentError(AI_EMPTY_TEXT_ERROR)
    text = raw.decode('utf-8', errors='replace').strip()
    if not text:
        raise AiUnsupportedDocumentError(AI_EMPTY_TEXT_ERROR)
    return text[:AI_MAX_INPUT_CHARS]


def _completion_url(base_url: str) -> str:
    """Собирает адрес метода chat/completions из базового URL шлюза."""
    return f'{base_url.rstrip("/")}/{_COMPLETION_PATH}'


def _request_completion(
    payload: dict,
    *,
    api_key: str,
    base_url: str,
) -> dict:
    """Отправляет запрос к модели и возвращает разобранный JSON.

    Это единственная точка выхода в сеть: тесты подменяют её, чтобы не ходить
    в интернет и не использовать реальный ключ.
    """
    request = urllib.request.Request(
        _completion_url(base_url),
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
            'Accept': 'application/json',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(request, timeout=AI_REQUEST_TIMEOUT) as response:
            return json.loads(response.read().decode('utf-8'))
    except (urllib.error.URLError, OSError, ValueError) as error:
        logger.warning(
            'Запрос к модели завершился ошибкой: %s', type(error).__name__
        )
        raise AiGenerationError(AI_UNAVAILABLE_ERROR) from error


def _parse_completion(data: dict) -> str:
    """Достаёт текст ответа модели, отбрасывая непригодные ответы."""
    try:
        content = data['choices'][0]['message']['content']
    except (KeyError, IndexError, TypeError) as error:
        logger.warning('Модель вернула ответ неизвестной структуры.')
        raise AiGenerationError(AI_UNAVAILABLE_ERROR) from error
    if not isinstance(content, str) or not content.strip():
        logger.warning('Модель вернула пустой текст.')
        raise AiGenerationError(AI_UNAVAILABLE_ERROR)
    return content.strip()


def generate_lecture_content(file_obj, filename: str) -> str:
    """Генерирует содержание лекции по загруженному документу.

    Ничего не сохраняет: файл и лекция остаются неизменными, результат
    возвращается вызывающему коду как обычный текст.
    """
    text = extract_document_text(file_obj, filename)
    base_url, model, api_key = _ai_settings()
    payload = {
        'model': model,
        'messages': [
            {'role': 'system', 'content': _SYSTEM_PROMPT},
            {'role': 'user', 'content': text},
        ],
        'temperature': 0.3,
        'max_tokens': AI_MAX_OUTPUT_TOKENS,
    }
    return _parse_completion(
        _request_completion(payload, api_key=api_key, base_url=base_url)
    )
