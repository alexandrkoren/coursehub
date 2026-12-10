
# CourseHub — Database Design

## 1. Database

The application uses SQLite as its database engine.

Django ORM is the primary interface for database operations.

Use Django's standard SQLite database backend.

The database file must be stored outside publicly accessible directories.

## 2. Main Entities

### User

Custom user model extending Django AbstractUser.

Important attributes:
- id
- username
- email
- password
- role
- first_name
- last_name

Roles:
- admin
- teacher
- student

### Course

Represents an educational course.

Conceptual attributes:
- id
- title
- description
- created_at
- updated_at

Relationships:
- Courses have teachers.
- Courses have enrolled students.
- Courses contain assignments.

Implementation notes (`courses` app):
- `Course.teacher` — один преподаватель на курс: nullable ForeignKey на пользователя
  с ролью `teacher`, `on_delete=SET_NULL`.
- При удалении преподавателя курс сохраняется с пустым `teacher`.
- Лекции курса удаляются вместе с курсом (`on_delete=CASCADE`).

### Lecture

Represents a lecture of a course.

Conceptual attributes:
- id
- course
- title
- content
- order
- created_at
- updated_at

Implementation notes (`courses` app):
- `Lecture.course` — ForeignKey на курс, `on_delete=CASCADE`.
- Лекции упорядочены по `order`, затем по времени создания.
- `Lecture.document` — необязательный `FileField` (`blank=True`, без `null`):
  документ лекции, который скачивают студенты.
- Разрешённые расширения и лимит размера заданы константами `courses.models`
  (`LECTURE_DOCUMENT_EXTENSIONS`, `LECTURE_DOCUMENT_MAX_SIZE`) и проверяются
  валидатором поля `validate_lecture_document`, поэтому правило действует и в
  форме, и в админке.
- Файлы сохраняются в `MEDIA_ROOT` по пути `lectures/<course_id>/<имя>`
  (`lecture_document_upload_to`), имя очищается через `get_valid_filename`.
- Изменение схемы внесено миграцией `courses/0002_lecture_document.py`.

### CourseEnrollment

Represents a student's enrollment in a course.

Conceptual relationships:
- student -> User
- course -> Course

Implementation notes (`courses` app):
- `CourseEnrollment.course` — ForeignKey на `Course`, `on_delete=CASCADE`,
  `related_name='enrollments'`.
- `CourseEnrollment.student` — ForeignKey на пользователя с ролью `student`
  (`limit_choices_to`), `on_delete=CASCADE`, `related_name='enrollments'`.
- `Course.students` — `ManyToManyField` на пользователя через `CourseEnrollment`,
  `related_name='enrolled_courses'`.
- Дубли записей запрещены ограничением `unique_course_enrollment`
  (`UniqueConstraint(fields=('course', 'student'))`).
- Запись на курс не влияет на права чтения: курс и лекции по-прежнему доступны
  любому аутентифицированному пользователю.
- Изменение схемы внесено миграцией `courses/0003_courseenrollment_course_students_and_more.py`.

### Quiz

Represents a test (контрольная работа) of a course.

Conceptual attributes:
- id
- course
- title
- question_count
- lectures
- created_at
- updated_at

Implementation notes (`courses` app):
- `Quiz.course` — ForeignKey на `Course`, `on_delete=CASCADE`, `related_name='quizzes'`.
- `Quiz.lectures` — `ManyToManyField` на `Lecture` (`related_name='quizzes'`): работа
  опирается на выбранные лекции курса.
- `Quiz.question_count` — число вопросов в каждом варианте, проверяется валидаторами
  `1…QUIZ_MAX_QUESTION_COUNT` (`QUIZ_MAX_QUESTION_COUNT = 20`).
- Варианты работы генерируются моделью; их количество равно числу записанных на курс
  студентов на момент генерации.

### QuizVariant

Represents one variant of a quiz.

Conceptual attributes:
- id
- quiz
- number
- questions
- created_at

Implementation notes (`courses` app):
- `QuizVariant.quiz` — ForeignKey на `Quiz`, `on_delete=CASCADE`,
  `related_name='variants'`.
- `questions` — `JSONField` со списком вопросов
  `{'text': str, 'options': [str, ...], 'correct': int}`; структуру проверяет
  `courses.ai._parse_quiz_payload`, а не база данных: вопросы приходят от модели одним
  JSON-документом и всегда читаются вместе с вариантом, поэтому нормализация в отдельные
  таблицы здесь не нужна.
- Номера вариантов уникальны внутри работы: ограничение `unique_quiz_variant`
  (`UniqueConstraint(fields=('quiz', 'number'))`), нумерация с 1.

### QuizAttempt

Represents one student attempt to pass a quiz.

Conceptual attributes:
- id
- quiz
- variant
- student
- answers
- score
- max_score
- created_at

Implementation notes (`courses` app):
- `QuizAttempt.quiz` / `QuizAttempt.variant` — ForeignKey с `on_delete=CASCADE`,
  `related_name='attempts'`.
- `QuizAttempt.student` — ForeignKey на пользователя с ролью `student`,
  `related_name='quiz_attempts'`.
- `answers` — `JSONField` со списком индексов выбранных вариантов ответа.
- Одна попытка на студента: ограничение `unique_quiz_attempt`
  (`UniqueConstraint(fields=('quiz', 'student'))`).
- Оценка хранится как `score` (число верных ответов) и `max_score` (число вопросов).
- Правильные ответы не отдаются студенту до отправки формы: страница прохождения
  сериализует только тексты вопросов и варианты ответов.
- Изменение схемы внесено миграцией `courses/0004_quiz_quizvariant_quizattempt_and_more.py`.

### AssignmentTopic

Represents a topic or category within a course.

Conceptual attributes:
- id
- title
- description
- course

### Assignment

Represents a programming or research assignment.

Conceptual attributes:
- id
- title
- description
- topic
- deadline
- max_score
- created_at
- updated_at

Assignments belong to a course and may be associated with a topic.

### Submission

Represents one student attempt to complete an assignment.

Conceptual attributes:
- id
- student
- assignment
- uploaded_file
- submitted_at
- status
- attempt_number

Multiple submissions per student and assignment must be supported.

Previous attempts must not be overwritten.

### TestResult

Represents automated evaluation results.

Conceptual attributes:
- id
- submission
- status
- score
- passed_tests
- total_tests
- execution_time
- report
- created_at

### Grade

Represents manual evaluation by a teacher.

Conceptual attributes:
- id
- submission
- teacher
- score
- comment
- created_at
- updated_at

Automated test results and manual grades must remain separate.

## 3. Relationship Overview

- User (teacher) -> Course: в текущей реализации один преподаватель на курс
  (`Course.teacher`, nullable ForeignKey, `on_delete=SET_NULL`); many-to-many
  остаётся возможным расширением.
- User (student) <-> Course: many-to-many through CourseEnrollment.
- Course -> Quiz: one-to-many (контрольная работа принадлежит курсу).
- Quiz -> QuizVariant: one-to-many (варианты работы; уникальны по номеру внутри работы).
- Quiz + User (student) -> QuizAttempt: one-to-many со стороны работы, но не более одной
  попытки на студента (ограничение `unique_quiz_attempt`).
- Course -> AssignmentTopic: one-to-many.
- Course -> Assignment: one-to-many.
- AssignmentTopic -> Assignment: one-to-many.
- User (student) -> Submission: one-to-many.
- Assignment -> Submission: one-to-many.
- Submission -> TestResult: one-to-many.
- Submission -> Grade: one-to-many or one-to-one, depending on the grading history requirements.

## 4. Database Constraints

- Use ForeignKey relationships explicitly.
- Use appropriate on_delete behavior.
- Prevent duplicate course enrollments.
- Preserve submission history.
- Validate score boundaries.
- Add indexes for frequently queried fields.
- Use database constraints where appropriate.
- Use Django-compatible constraints supported by SQLite.

## 5. SQLite-Specific Considerations

- Use Django ORM for all database operations.
- Do not use PostgreSQL-specific features or extensions.
- Avoid long-running database transactions.
- Keep database transactions short.
- Do not hold database transactions open during student code execution.
- Consider SQLite's limitations regarding concurrent write operations.
- Use atomic transactions for operations that require consistency.
- Do not access or modify the SQLite database file directly from application code.

All schema changes must be managed through Django migrations.

## 6. Important Notes

This document describes the conceptual data model.

Before implementing or changing models:
1. Inspect the existing codebase.
2. Check existing models and migrations.
3. Identify existing relationships.
4. Do not create duplicate models.
5. Do not make destructive database changes without explicit approval.

Update this document when the database architecture changes.

## 7. Future Database Migration

SQLite is the current database engine.

If the application eventually requires higher write concurrency or distributed deployment, PostgreSQL migration may be considered.

Keep database operations as portable as reasonably possible to simplify a potential future migration.
