# BRIEF — CourseHub

Бриф существующего проекта. Документ описывает только то, что есть в репозитории
`c:\Programming\sber_projects\coursehub`, и ссылается на конкретные файлы, классы,
маршруты, тесты и вывод команд. Ссылки даны в формате `файл:строка` или `файл` +
имя класса/функции. Всё, что не удалось подтвердить запуском, помечено отдельно
(§11). Документ составлен как основание для учебного задания (`ASSIGNMENT.md`).

## 1. Название и цель

CourseHub — учебная веб-платформа на Django для организации вузовских курсов:
администратор управляет курсами и пользователями, преподаватель ведёт лекции с
документами и контрольные работы, студент записывается на курс, читает материалы,
проходит тест и видит свою оценку. Система автоматизирует цепочку «курс → лекции →
контрольная работа → прохождение → результат». Архитектурные ограничения, заданные
с самого начала: все права проверяются на сервере в сервисном слое
(`courses/services.py`), ключ внешней модели хранится только в `.env` и не попадает
в браузер (`courses/ai.py:1-10`), а загруженные документы отдаются исключительно через
вьюху с проверкой входа, а не по `MEDIA_URL` (`courses/views.py:354`).

## 2. Роли и сценарии

Роли определены в кастомной модели пользователя: `accounts/models.py:7` (`User`),
`accounts/models.py:10` (`User.Role`: `admin` / `teacher` / `student`). Доступ в
`/admin/` не задаётся вручную: флаг `is_staff` вычисляется из роли при каждом
сохранении (`accounts/models.py:45`), права администратора реализованы переопределением
`has_perm`/`has_module_perms` (`accounts/models.py:33`, `accounts/models.py:39`).

Таблица «действие × роль». Коды ответов — по коду вьюх и сервисов.

| Действие | admin | teacher владелец курса | другой teacher | student | аноним | Где реализовано |
|---|---|---|---|---|---|---|
| Список курсов `/courses/` | 200 | 200 | 200 | 200 | 302 → вход | `CourseIndexView`, `courses/views.py:98` |
| Страница курса `/courses/<id>/` | 200 | 200 | 200 | 200 | 302 → вход | `CourseDetailView`, `courses/views.py:131` |
| Создать / изменить / удалить курс | 200 / 302 | 403 | 403 | 403 | 403 | `CourseAdminRequiredMixin`, `courses/views.py:60`; вьюхи `:173`, `:195`, `:217` |
| Создать / изменить / удалить лекцию | 200 / 302 | 200 / 302 | 403 | 403 | 403 | `LectureManagementMixin`, `courses/views.py:74`; вьюхи `:264`, `:294`, `:332` |
| Скачать документ лекции | 200 | 200 | 200 | 200 | 302 → вход | `LectureDocumentDownloadView`, `courses/views.py:354`; нет файла → 404 |
| Сгенерировать содержание лекции (AJAX, POST) | 200 | 200 | 403 | 403 | 302 → вход | `LectureContentGenerateView`, `courses/views.py:379`; ошибки 400 / 502 / 503 |
| Записаться на курс / отписаться (POST) | 403 | 403 | 403 | 302 | 302 → вход | `CourseEnrollView` `courses/views.py:238`, `CourseUnenrollView` `:253`; `can_enroll` `courses/services.py:56` |
| Создать / сгенерировать / удалить контрольную работу | 200 / 302 | 200 / 302 | 403 | 403 | 302 → вход | `QuizManagementMixin` `courses/views.py:442`; вьюхи `:468`, `:541`, `:566` |
| Страница работы: варианты с ответами | видит | видит | 403 на управление | не видит (только кнопку) | 302 → вход | `QuizDetailView`, `courses/views.py:502` |
| Пройти тест (GET/POST) | 403 | 403 | 403 | 200 / 302 | 302 → вход | `QuizTakeView` `:591`; `take_quiz` `courses/services.py:248` |
| Посмотреть результат | любой | попытки своих курсов | 404 | только свой (иначе 404) | 302 → вход | `QuizResultView.get_queryset`, `courses/views.py:688` |

Наблюдение по коду: у `CourseAdminRequiredMixin` и `LectureManagementMixin` задан
`raise_exception = True` (`courses/views.py:67`, `courses/views.py:77`), поэтому
анонимный запрос к этим маршрутам получает 403, а не редирект. У `QuizManagementMixin`
этот флаг намеренно не включён (`courses/views.py:442-447`), поэтому аноним там
получает 302. Поведение анонима именно на маршрутах курсов и лекций отдельным тестом
не зафиксировано — см. §10.

## 3. Функциональность по факту

### 3.1 Курсы
Список курсов считает связанные объекты одним запросом: `lectures_count`,
`students_count` через `Count(..., distinct=True)` и `is_enrolled` через `Exists`
(`courses/views.py:105-123`). Создание, правка и удаление курса доступны только
администратору (`CourseAdminRequiredMixin`), форма — `CourseForm`
(`courses/forms.py:39`), роль преподавателя проверяется дважды: в форме
(`clean_teacher`, `courses/forms.py:65`) и в модели (`Course.clean`,
`courses/models.py:104`). Шаблоны: `courses/templates/courses/index.html`,
`course_form.html`, `confirm_delete.html`. Тесты: `tests/test_courses.py` (43 теста,
классы `TestCourseModel`, `TestCourseForm`, `TestCoursePages`, `TestCourseCrud`,
`TestLectureManagement`, `TestCourseServices`).

### 3.2 Лекции и документы
Форма лекции содержит поля «Тема», «Добавить документ», «Содержание», «Порядок»
(`courses/forms.py:73-91`); виджет документа русифицирован подклассом
`_LectureDocumentInput` (`courses/forms.py:27`). Документ — необязательный `FileField`
(`courses/models.py:178`), валидатор `validate_lecture_document` (`courses/models.py:48`)
разрешает `.pdf`, `.md`, `.markdown`, `.txt`, `.rst`, ограничивает размер 5 МБ и
отклоняет пустой файл; путь загрузки `lecture_document_upload_to`
(`courses/models.py:38`) берёт только имя файла, очищает его `get_valid_filename` и
раскладывает по `lectures/<course_id>/`. Скачивание идёт через
`LectureDocumentDownloadView` (`courses/views.py:354`): проверка `can_view_course`
(`courses/services.py:51`), `FileResponse(as_attachment=True)`, 404 при отсутствии
файла. Замена, очистка и удаление файла выполняются в сервисах
(`update_lecture` `courses/services.py:91`, `delete_lecture` `:133`). Тесты:
`tests/test_lecture_documents.py` (51 тест: модель и путь, форма, загрузка, скачивание,
права, жизненный цикл, страницы).

### 3.3 Запись на курс
Связь курсов и студентов — many-to-many через явную модель `CourseEnrollment`
(`courses/models.py:125`) с ограничением `unique_course_enrollment`; на стороне курса
поле `students` (`courses/models.py:85`). Операции идемпотентны: `enroll_student`
(`courses/services.py:145`, `get_or_create`), `unenroll_student` (`:155`, `delete`).
Кнопки «Записаться»/«Отписаться» и счётчик студентов есть в списке курсов и на странице
курса (`courses/templates/courses/index.html`, `course_detail.html`). Отдельного файла
тестов записи на курс нет — факт зафиксирован в §10; поведение косвенно задействовано
в тестах контрольных работ (`enrolled_student`, `second_student` в
`tests/test_quizzes.py`).

### 3.4 Генерация содержания лекции
Кнопка «Сгенерировать» в форме лекции (`courses/templates/courses/lecture_form.html`)
активна только для текстовых форматов и отправляет POST на
`courses:lecture_generate_content`; вьюха `LectureContentGenerateView`
(`courses/views.py:379`) отвечает JSON `{'content': …}` либо безопасным `{'error': …}`
с кодом 400/502/503. Вся работа с моделью вынесена в `courses/ai.py`: чтение параметров
из `.env` (`_read_env_file` `:86`, `_ai_settings` `:111`), извлечение текста
(`extract_document_text` `:135`), единственная точка выхода в сеть
(`_request_completion` `:163`), генерация (`generate_lecture_content` `:207`), строгий
разбор ответа и исключения `AiNotConfiguredError`, `AiGenerationError`,
`AiUnsupportedDocumentError` (`:66-75`). Тесты: `tests/test_lecture_ai.py` (44 теста,
сеть полностью подменяется через `monkeypatch`).

### 3.5 Контрольные работы
Сущности: `Quiz` (`courses/models.py:197`), `QuizVariant` (`:235`), `QuizAttempt`
(`:269`). Преподаватель создаёт работу, указав название, количество вопросов и лекции
формой `QuizForm` (`courses/forms.py:99`). Кнопка «Сгенерировать тест» (POST
`courses:quiz_generate`, `courses/views.py:541`) запускает
`generate_quiz_variants` (`courses/services.py:220`): вариантов ровно столько, сколько
студентов записано на курс на момент генерации (`:229`), материал собирается из текста
лекций и текстовых документов (`build_quiz_material` `:200`, PDF пропускается), ответ
модели строго проверяется (`courses/ai.py:273-355`), запись вариантов — в
`transaction.atomic()` (`:237`), перегенерация запрещена, если уже есть попытки (`:227`).
Прохождение: вариант выбирается по наименьшему числу попыток, затем по номеру
(`pick_quiz_variant` `:296`), попытка одна (`take_quiz` `:248`, `get_or_create` +
`unique_quiz_attempt`), балл считается сравнением с `correct` (`:264`), правильные
ответы не попадают на страницу прохождения (`courses/views.py:653-673`). Результат и
разбор ответов — `QuizResultView` (`courses/views.py:676`, разбор в `:701`). Тесты:
`tests/test_quizzes.py` (73 теста).

## 4. Модель данных

Модели приложения `courses` — `courses/models.py`; пользователь — `accounts/models.py`.

| Сущность | Поля и связи | Ограничения и поведение | Источник |
|---|---|---|---|
| `User` | `AbstractUser` + `role` (по умолчанию `student`), свойства `is_admin`, `has_admin_access` | `is_staff` синхронизируется с ролью в `save()`; `has_perm`/`has_module_perms` дают админу все права | `accounts/models.py:7`, `:23`, `:28`, `:33`, `:39`, `:45` |
| `Course` | `title` 200, `description` (blank), `teacher` FK (nullable, `SET_NULL`, `related_name='courses'`, `limit_choices_to` роль `teacher`), `students` M2M через `CourseEnrollment`, `created_at` (индекс), `updated_at` | `ordering=('title',)`; `clean()` запрещает не-преподавателя в поле `teacher` | `courses/models.py:67`, `:104` |
| `CourseEnrollment` | `course` FK (`CASCADE`, `enrollments`), `student` FK (`CASCADE`, `enrollments`, роль `student`), `created_at` (индекс) | `unique_course_enrollment` на `(course, student)` | `courses/models.py:125` |
| `Lecture` | `course` FK (`CASCADE`, `lectures`), `title` 200, `content`, `document` (`FileField`, blank), `order` (default 0), `created_at`, `updated_at` | `ordering=('order', 'created_at')`; валидатор документа | `courses/models.py:167` |
| `Quiz` | `course` FK (`CASCADE`, `quizzes`), `title` 200, `question_count` (валидаторы 1…20), `lectures` M2M (`related_name='quizzes'`), `created_at`, `updated_at` | `ordering=('-created_at',)` | `courses/models.py:197` |
| `QuizVariant` | `quiz` FK (`CASCADE`, `variants`), `number`, `questions` `JSONField`, `created_at` | `unique_quiz_variant` на `(quiz, number)`; `ordering=('number',)` | `courses/models.py:235` |
| `QuizAttempt` | `quiz` FK (`CASCADE`, `attempts`), `variant` FK (`CASCADE`, `attempts`), `student` FK (`CASCADE`, `quiz_attempts`, роль `student`), `answers` `JSONField`, `score`, `max_score`, `created_at`; свойство `percent` | `unique_quiz_attempt` на `(quiz, student)` | `courses/models.py:269`, `:318` |

Миграции: `courses/migrations/0001_initial.py`, `0002_lecture_document.py`,
`0003_courseenrollment_course_students_and_more.py`,
`0004_quiz_quizvariant_quizattempt_and_more.py`; `accounts/migrations/0001_initial.py`,
`0002_sync_admin_staff_flag.py` (проверено списком файлов каталогов миграций).
Структура вопросов варианта — `{'text': str, 'options': [str, …], 'correct': int}`,
описана в `docs/database.md` (раздел «QuizVariant»).

## 5. Маршруты

Корневые маршруты (`coursehub/urls.py:22-27`): `''` → `home` (заглушка),
`accounts/` → `accounts.urls`, `courses/` → `courses.urls`, `admin/` → админка Django.

Маршруты `accounts` (`accounts/urls.py:10-14`): `accounts/signup/` → `accounts:signup`
(`SignUpView`), `accounts/login/` → `accounts:login` (`SignInView`),
`accounts/logout/` → `accounts:logout` (`LogoutView`).

Маршруты `courses` — 18 путей (`courses/urls.py:28-79`):

| URL | name | Вьюха | Доступ |
|---|---|---|---|
| `/courses/` | `index` | `CourseIndexView` | любой авторизованный |
| `/courses/create/` | `create` | `CourseCreateView` | только админ |
| `/courses/<id>/` | `detail` | `CourseDetailView` | любой авторизованный |
| `/courses/<id>/update/` | `update` | `CourseUpdateView` | только админ |
| `/courses/<id>/delete/` | `delete` | `CourseDeleteView` | только админ |
| `/courses/<id>/enroll/` | `enroll` | `CourseEnrollView` | только студент |
| `/courses/<id>/unenroll/` | `unenroll` | `CourseUnenrollView` | только студент |
| `/courses/<course_id>/lectures/create/` | `lecture_create` | `LectureCreateView` | админ или преподаватель курса |
| `/courses/lectures/<id>/update/` | `lecture_update` | `LectureUpdateView` | админ или преподаватель курса |
| `/courses/lectures/<id>/delete/` | `lecture_delete` | `LectureDeleteView` | админ или преподаватель курса |
| `/courses/lectures/<id>/document/` | `lecture_document_download` | `LectureDocumentDownloadView` | любой авторизованный |
| `/courses/lectures/generate-content/` | `lecture_generate_content` | `LectureContentGenerateView` | админ или преподаватель курса |
| `/courses/<course_id>/quizzes/create/` | `quiz_create` | `QuizCreateView` | админ или преподаватель курса |
| `/courses/quizzes/<id>/` | `quiz_detail` | `QuizDetailView` | любой авторизованный |
| `/courses/quizzes/<id>/generate/` | `quiz_generate` | `QuizGenerateView` | админ или преподаватель курса |
| `/courses/quizzes/<id>/delete/` | `quiz_delete` | `QuizDeleteView` | админ или преподаватель курса |
| `/courses/quizzes/<id>/take/` | `quiz_take` | `QuizTakeView` | записанный студент |
| `/courses/quizzes/attempts/<id>/` | `quiz_result` | `QuizResultView` | студент — свой, преподаватель — своего курса, админ — любой |

Целостность маршрутов закреплена тестом `TestQuizRoutes` в `tests/test_quizzes.py`
(проверяются пути всех шести маршрутов контрольных работ и сохранность маршрутов лекций).

## 6. Технологии и окружение

- Python 3.15, Django 6.1.4, виртуальное окружение `.venv` (`requirements.txt`).
- SQLite (`coursehub/settings.py:84-89`), доступ только через Django ORM
  (`docs/database.md` §5: без сырого SQL и без PostgreSQL-специфики).
- Django ORM, Django Templates, Bootstrap 5 через CDN (`templates/base.html:7-11`,
  `:43-46`), без собственных CSS/JS-файлов и без каталога `static/`.
- pytest 9.2.0 + pytest-django 4.14.0; настройки в `pytest.ini`
  (`DJANGO_SETTINGS_MODULE = coursehub.settings`, `testpaths = tests`).
- Загруженные файлы: `MEDIA_ROOT = BASE_DIR / 'media'` (`coursehub/settings.py:131`),
  раздача `MEDIA_URL` в `coursehub/urls.py` намеренно не подключена.
- Параметры внешней модели — только имена переменных в `.env`:
  `TRAINING_BASE_URL`, `TRAINING_MODEL`, `TRAINING_API_KEY` (`courses/ai.py:39-42`).
  Значения не выводятся ни в шаблоны, ни в ответы, ни в логи.
- Кастомный пользователь: `AUTH_USER_MODEL = 'accounts.User'`
  (`coursehub/settings.py:44`), вход/выход — `LOGIN_URL`, `LOGIN_REDIRECT_URL`,
  `LOGOUT_REDIRECT_URL` (`:47-49`).
- Правило проекта: новые зависимости не добавляются; HTTP и разбор `.env` — только
  стандартная библиотека (`AGENTS.md` §2, `docs/security.md` §6).

## 7. Архитектурные решения и их причины

1. **Сервисный слой — единственное место правил доступа.** Проверки собраны в
   `courses/services.py` (`can_manage_course` `:30`, `can_manage_lectures` `:39`,
   `can_view_course` `:51`, `can_enroll` `:56`, `is_enrolled` `:61`), а операции
   начинаются с `_ensure_can_manage_lectures` (`:315`) или `_ensure_can_enroll` (`:161`).
   Вьюхи не дублируют правила, а вызывают сервис; это соответствует
   `docs/arcitecture.md` §3 («Services — business logic and workflows»).
2. **Одна точка чтения.** `can_view_course` возвращает `user.is_authenticated`
   (`courses/services.py:51`): курс и лекции открыты любому вошедшему, а запись на курс
   на чтение не влияет. Проверка вызывается и на странице курса, и при скачивании
   документа (`courses/views.py:368`).
3. **Документ отдаётся вложением через вьюху, а не по `MEDIA_URL`.** Это выполняет
   требование `docs/security.md` §3 («Do not expose private uploads through unrestricted
   public URLs»): путь на диске не раскрывается, браузер не рендерит содержимое,
   ответ содержит `Content-Disposition: attachment`.
4. **Связь студентов и курсов — M2M через явную модель.** `CourseEnrollment` запрещает
   дубли ограничением и оставляет место для будущих атрибутов записи
   (`docs/database.md` §2–§4).
5. **Вопросы контрольной работы хранятся в `JSONField`.** Их присылает модель одним
   JSON-документом, а читаются они всегда вместе с вариантом; структуру проверяет
   `courses.ai._parse_quiz_payload`, а не база (обоснование — `docs/database.md`,
   раздел «QuizVariant»).
6. **Одна попытка на тест.** Гарантируется ограничением `unique_quiz_attempt` и
   `get_or_create` в `take_quiz` (`courses/services.py:269`); повторная отправка формы
   возвращает существующую попытку и не перезаписывает балл.
7. **Вариант выбирается по числу попыток.** `pick_quiz_variant` (`:296`) берёт вариант
   с наименьшим числом попыток, затем с меньшим номером — детерминированно, поэтому
   страница прохождения и проверка ответов работают с одним вариантом.
8. **Генерация контрольной работы — один запрос к модели.** Вариантов может быть до
   `AI_QUIZ_MAX_VARIANTS = 20` (`courses/ai.py:52`), поэтому ответ длиннее конспекта
   (`AI_QUIZ_MAX_OUTPUT_TOKENS = 4000`), а материал обрезается до
   `AI_MAX_INPUT_CHARS = 20 000` (`courses/ai.py:35`).
9. **Единая точка выхода в сеть.** `_request_completion` (`courses/ai.py:163`) —
   единственное место HTTP-вызова; тесты подменяют её через `monkeypatch`, поэтому
   прогон не ходит в интернет и не использует реальный ключ.
10. **Счётчики с `distinct=True`.** В списке курсов два `Count` в одном запросе без
    `distinct` перемножили бы строки (`courses/views.py:105-114`).

## 8. Безопасность

Реализация сверена с `docs/security.md`:

- **RBAC на сервере** (§2): роли `admin` / `teacher` / `student` (`accounts/models.py:10`),
  проверки в сервисах, миксинах вьюх (`courses/views.py:60`, `:74`, `:442`) и в админке
  (`accounts/admin.py`: роль в `list_display`, массовые действия назначения роли).
- **Загрузка файлов** (§3): белый список расширений и лимит 5 МБ
  (`courses/models.py:15`, `:22`), проверка на уровне валидатора поля
  (`validate_lecture_document` `:48`), MIME клиента не используется, имя файла
  очищается и берётся только basename (`lecture_document_upload_to` `:38`),
  файлы лежат вне статики, прямого доступа по URL нет.
- **Секреты** (§6): ключ модели читается из `.env`/окружения в `courses/ai.py:111`,
  не попадает в шаблоны (проверено: поиск `TRAINING`, `Bearer`, адреса шлюза по
  `templates/` и `courses/templates/` не находит совпадений), в ответы API не попадает,
  ошибки возвращаются безопасными сообщениями (`AI_UNAVAILABLE_ERROR`,
  `AI_NOT_CONFIGURED_ERROR` в `courses/ai.py:30-31`).
- **Веб-безопасность** (§7): CSRF-токен во всех формах (`{% csrf_token %}` во всех
  шаблонах форм), действия изменения только методом POST (`enroll`, `unenroll`,
  `quiz_generate`, `lecture_generate_content`, удаления), тексты выводятся как текст
  (`linebreaksbr`, `textContent` в JS), SQL — только через ORM.
- **Коды ответов**: 403 — нет прав у вошедшего пользователя; 404 — чужой объект или
  отсутствующий ресурс (чужая попытка теста, лекция без документа); 302 — аноним там,
  где стоит только `LoginRequiredMixin`.
- **Ошибки** (§8): на сервере логируются `logger.exception`/`logger.warning`
  (`courses/views.py`, `courses/ai.py`), клиенту отдаётся короткое сообщение без
  трассировок, путей и адресов.

## 9. Качество и проверка

Фактический вывод команд в этом репозитории:

| Команда | Результат |
|---|---|
| `python manage.py check` | `System check identified no issues (0 silenced).` |
| `python manage.py makemigrations --check --dry-run` | `No changes detected` |
| `python -m pytest --collect-only -q` | 272 теста в 9 файлах |
| `python -m pytest` | 272 пройдено, падений нет (прогон частями, см. ниже) |

Разбивка собранных тестов: `test_accounts.py` 7, `test_admin_roles.py` 26,
`test_auth.py` 15, `test_courses.py` 43, `test_home.py` 2, `test_lecture_ai.py` 44,
`test_lecture_documents.py` 51, `test_quizzes.py` 73, `test_seed_command.py` 11 —
итого 272.

Особенность прогона: полный запуск одной командой в этом терминале дважды прерывался
по таймауту среды, поэтому тесты выполнены тремя вызовами и суммарно дали те же 272
пройденных теста: 137 (accounts + admin_roles + auth + courses + home + lecture_ai),
62 (lecture_documents + seed_command) и 73 (quizzes, двумя фильтрами: 34 + 39). Все три
вызова завершились с кодом возврата 0 и без падений.

Что именно проверяют тесты:

- `tests/test_accounts.py` — кастомная модель пользователя и значения ролей.
- `tests/test_auth.py` — регистрация (роль всегда `student`, занятые логин и email),
  вход, выход, поведение сессии и редиректы.
- `tests/test_home.py` — публичная главная страница.
- `tests/test_admin_roles.py` — синхронизация `is_staff` с ролью, права администратора,
  доступ в `/admin/`, массовые действия назначения роли, запрет изменения `is_superuser`.
- `tests/test_courses.py` — модель и форма курса, страницы списка и курса, CRUD курсов,
  управление лекциями, матрица прав.
- `tests/test_lecture_documents.py` — путь загрузки, валидация расширений и размера,
  загрузка, скачивание (вложение), права, замена/очистка/удаление файла, разметка
  страниц.
- `tests/test_lecture_ai.py` — чтение `.env`, извлечение текста, вызов модели (сеть
  подменяется), кнопка «Сгенерировать», endpoint генерации, отсутствие секретов в ответах.
- `tests/test_quizzes.py` — модели и ограничения, форма работы, права, генерация
  вариантов (успех и сбои без изменения БД), прохождение и баллы, единственная попытка,
  результат и его приватность, удаление работы, раздел «Контрольные работы» на странице
  курса, маршруты.
- `tests/test_seed_command.py` — команда `seed_demo`, её состав и идемпотентность,
  изоляция чужих данных при `--clear`.

Общие фикстуры — `tests/conftest.py`: `make_user`, `student_user`, `teacher_user`,
`admin_user`, `user_password`, `course_factory`, `course`, `course_without_teacher`,
`lecture`. Тесты документов и контрольных работ переопределяют `MEDIA_ROOT` на
`tmp_path`, поэтому рабочий каталог `media/` ими не засоряется (в `media/` лежит один
пользовательский файл, загруженный через приложение).

Дополнительно проверено поиском по репозиторию: в `templates/` и `courses/templates/`
нет строк `TRAINING`, `Bearer` и адреса шлюза модели.

## 10. Ограничения и открытые вопросы

Наблюдения, которые важно знать до проектирования задания (все — по коду из §2–§8):

1. **Запись на курс не ограничивает чтение.** `can_view_course` пускает любого
   вошедшего (`courses/services.py:51`), поэтому студент видит лекции и документы курса,
   на который не записан. Запись влияет только на прохождение теста.
2. **PDF не участвует в генерации.** Файл `.pdf` загружается и скачивается, но в модель
   уходит только текст лекции и текстовые документы (`build_quiz_material`,
   `courses/services.py:200`): парсера PDF нет, новые зависимости не добавляются.
3. **Нет дедлайнов и таймера**, попытка одна (`unique_quiz_attempt`), повторная отправка
   формы не перезаписывает результат.
4. **Оценка — `score`/`max_score` и проценты** (`QuizAttempt.percent`,
   `courses/models.py:318`); пятибалльной шкалы нет.
5. **Нет rate limiting и кэширования** ответов модели; защита ограничена правами,
   валидацией и таймаутом запроса (`AI_REQUEST_TIMEOUT = 60`, `courses/ai.py:37`).
6. **Один преподаватель на курс** (`Course.teacher`, nullable FK); many-to-many из
   `docs/database.md` §3 остаётся расширением.
7. **Перегенерация работы** запрещена только при наличии попыток; лимита на число
   перегенераций и истории версий вопроса нет.
8. **Вопросы и попытки правятся только в `/admin/`**, ручной правки через интерфейс нет.
9. **Сиды не создают** записи на курсы, лекции и контрольные работы (README, раздел
   «Демо-данные»).
10. **Файла тестов записи на курс нет** (`tests/test_enrollment.py` отсутствует):
    маршруты `enroll`/`unenroll` и сервисы `enroll_student`/`unenroll_student` покрыты
    косвенно, через тесты контрольных работ.
11. **Аноним на маршрутах курсов и лекций получает 403, а не 302**: в
    `CourseAdminRequiredMixin` и `LectureManagementMixin` включён `raise_exception = True`
    (`courses/views.py:67`, `:77`). Отдельным тестом это поведение не зафиксировано —
    вывод сделан по коду.
12. **Файлы, удалённые через `/admin/` или каскадом с курсом, остаются в `media/`**
    (`update_lecture`, `delete_lecture`, `courses/services.py:91`, `:133`).
13. **Выбор варианта** «наименьшее число попыток, затем номер» (`:296`) не гарантирует
    равномерного распределения при малом числе попыток.

## 11. Источники

| Источник | Что взято |
|---|---|
| `AGENTS.md` (§2 стек, §4 правила разработки, §5 запрет Git, §6 безопасность) | ограничения проекта и требования к стилю |
| `README.md` (установка, роуты, «Документы лекций», «Контрольные работы», «Демо-данные») | пользовательское описание функций и маршрутов |
| `docs/arcitecture.md` (§2 приложения, §3 слои, §4 бизнес-правила) | назначение приложений и правило «логика в сервисах» |
| `docs/database.md` (§2 сущности, §3 связи, §4 ограничения) | модель данных и ограничения |
| `docs/security.md` (§2 доступ, §3 файлы, §6 секреты, §7 веб, §8 ошибки) | раздел «Безопасность» |
| `docs/testing.md` (§1–4) | принципы тестов и структура каталога `tests/` |
| `courses/models.py`, `services.py`, `views.py`, `urls.py`, `forms.py`, `ai.py`, `admin.py` | функциональность, права, коды ответов, константы |
| `accounts/models.py`, `accounts/urls.py`, `accounts/admin.py` | роли, аутентификация, админка пользователей |
| `coursehub/settings.py`, `coursehub/urls.py`, `pytest.ini`, `requirements.txt` | окружение, БД, `MEDIA_ROOT`, маршруты, зависимости |
| `tests/conftest.py`, `tests/test_*.py` | состав и назначение проверок |
| `python manage.py check`, `makemigrations --check`, `pytest --collect-only`, `pytest` | статусы и числа из §9 |

Не проверено запуском (только по коду или не проверялось вовсе):

- поведение анонима на маршрутах курсов и лекций (пункт 11 §10) — вывод по атрибуту
  `raise_exception`, отдельного теста нет;
- поведение с реальной внешней моделью: все тесты подменяют `_request_completion`,
  живой запрос в этом проходе не выполнялся;
- производительность под нагрузкой и глубина проверки SQL-запросов не измерялись.
