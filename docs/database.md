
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
