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

from .models import QUIZ_MAX_QUESTION_COUNT, QUIZ_OPTION_COUNT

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

# Контрольная работа генерируется одним запросом: вариантов может быть до
# AI_QUIZ_MAX_VARIANTS, поэтому ответ длиннее, чем у конспекта.
AI_QUIZ_MAX_VARIANTS = 20
AI_QUIZ_MAX_OUTPUT_TOKENS = 4000
_AI_QUIZ_SYSTEM_PROMPT = (
    'Ты преподаватель вуза. Составь контрольную работу по присланному материалу '
    'лекций на русском языке: ровно {variants} вариантов, в каждом ровно '
    '{questions} вопросов, у каждого вопроса ровно {options} варианта ответа и '
    'ровно один правильный. Варианты не должны повторять вопросы друг друга. '
    'Верни СТРОГО JSON без пояснений и без Markdown-обёрток в виде '
    '{{"variants": [{{"questions": [{{"text": "текст вопроса", '
    '"options": ["вариант 1", "вариант 2", "вариант 3", "вариант 4"], '
    '"correct": 0}}]}}]}}, где "correct" — индекс правильного варианта.'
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


def _quiz_system_prompt(question_count: int, variants_count: int) -> str:
    """Собирает системный запрос для генерации контрольной работы."""
    return _AI_QUIZ_SYSTEM_PROMPT.format(
        variants=variants_count,
        questions=question_count,
        options=QUIZ_OPTION_COUNT,
    )


def generate_quiz_variants(
    material: str,
    question_count: int,
    variants_count: int,
) -> list[list[dict]]:
    """Генерирует варианты контрольной работы по материалу лекций.

    Возвращает список вариантов, в каждом — список вопросов вида
    `{'text': str, 'options': [str, ...], 'correct': int}`. Ничего не сохраняет:
    запись вариантов в базу выполняет сервис `courses.services`.
    """
    if not 1 <= question_count <= QUIZ_MAX_QUESTION_COUNT:
        raise AiGenerationError('Недопустимое количество вопросов.')
    if not 1 <= variants_count <= AI_QUIZ_MAX_VARIANTS:
        raise AiGenerationError('Недопустимое количество вариантов.')
    text = (material or '').strip()[:AI_MAX_INPUT_CHARS]
    if not text:
        raise AiUnsupportedDocumentError('Нет материала для генерации работы.')
    base_url, model, api_key = _ai_settings()
    payload = {
        'model': model,
        'messages': [
            {
                'role': 'system',
                'content': _quiz_system_prompt(question_count, variants_count),
            },
            {'role': 'user', 'content': text},
        ],
        'temperature': 0.4,
        'max_tokens': AI_QUIZ_MAX_OUTPUT_TOKENS,
    }
    data = _request_completion(payload, api_key=api_key, base_url=base_url)
    return _parse_quiz_payload(data, question_count, variants_count)


def _parse_quiz_payload(
    data: dict,
    question_count: int,
    variants_count: int,
) -> list[list[dict]]:
    """Проверяет ответ модели и возвращает вопросы по вариантам."""
    try:
        content = data['choices'][0]['message']['content']
    except (KeyError, IndexError, TypeError) as error:
        logger.warning('Модель вернула ответ неизвестной структуры.')
        raise AiGenerationError(AI_UNAVAILABLE_ERROR) from error
    if not isinstance(content, str):
        logger.warning('Модель вернула ответ без текста.')
        raise AiGenerationError(AI_UNAVAILABLE_ERROR)
    raw_variants = _extract_variants(content)
    if len(raw_variants) != variants_count:
        logger.warning(
            'Модель вернула %s вариантов вместо %s.',
            len(raw_variants),
            variants_count,
        )
        raise AiGenerationError('Модель вернула другое количество вариантов.')
    return [
        _validate_questions(variant, question_count) for variant in raw_variants
    ]


def _extract_variants(content: str) -> list:
    """Достаёт список вариантов из текста ответа модели."""
    text = content.strip()
    if text.startswith('```'):
        text = '\n'.join(
            line
            for line in text.splitlines()
            if not line.strip().startswith('```')
        ).strip()
    try:
        parsed = json.loads(text)
    except ValueError as error:
        logger.warning('Ответ модели не является JSON.')
        raise AiGenerationError('Модель вернула ответ не в формате JSON.') from error
    if isinstance(parsed, dict):
        parsed = parsed.get('variants')
    if not isinstance(parsed, list):
        logger.warning('Модель вернула ответ неожиданной структуры.')
        raise AiGenerationError('Модель вернула ответ неожиданной структуры.')
    return parsed


def _validate_questions(variant, question_count: int) -> list[dict]:
    """Проверяет вопросы одного варианта работы."""
    if isinstance(variant, dict):
        variant = variant.get('questions')
    if not isinstance(variant, list) or len(variant) != question_count:
        logger.warning('Модель вернула другое количество вопросов.')
        raise AiGenerationError('Модель вернула другое количество вопросов.')
    return [_validate_question(item) for item in variant]


def _validate_question(item) -> dict:
    """Проверяет один вопрос и приводит его к ожидаемому виду."""
    if not isinstance(item, dict):
        logger.warning('Модель вернула вопрос неожиданной структуры.')
        raise AiGenerationError('Модель вернула вопрос неожиданной структуры.')
    text = item.get('text')
    options = item.get('options')
    correct = item.get('correct')
    if not isinstance(text, str) or not text.strip():
        raise AiGenerationError('Модель вернула вопрос без текста.')
    if not isinstance(options, list) or len(options) != QUIZ_OPTION_COUNT:
        raise AiGenerationError('Модель вернула неверное число вариантов ответа.')
    cleaned_options = [str(option).strip() for option in options]
    if any(not option for option in cleaned_options):
        raise AiGenerationError('Модель вернула пустой вариант ответа.')
    if isinstance(correct, bool) or not isinstance(correct, int):
        raise AiGenerationError('Модель не указала правильный вариант ответа.')
    if not 0 <= correct < QUIZ_OPTION_COUNT:
        raise AiGenerationError('Модель указала неверный правильный ответ.')
    return {
        'text': text.strip(),
        'options': cleaned_options,
        'correct': correct,
    }
