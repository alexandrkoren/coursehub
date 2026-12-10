
# CourseHub — AI Agent Instructions

## 1. Project Overview

CourseHub is a Django-based web application for managing university courses and student assignments.

The application provides three main user roles:

- **Admin** — manages courses, topics, assignments and users.
- **Teacher** — manages educational activities, reviews student submissions, evaluates work and provides feedback.
- **Student** — views assignments, submits solutions and receives evaluation results.

The main purpose of the application is to organize the educational process and automate the assessment of programming assignments.

## 2. Technology Stack

The project uses the following technologies:

- Python
- Django
- SQLite
- Django ORM
- Django Templates
- Bootstrap
- pytest

Do not introduce additional frameworks or major dependencies without discussing the need first.

## 3. Architecture

The project follows a modular Django monolithic architecture.

Main application modules:

- `accounts` — users, authentication and roles.
- `courses` — courses and course management.
- `assignments` — topics and assignments.
- `submissions` — student submissions and submission history.
- `autograding` — automated code evaluation.
- `grading` — manual assessment, grades and teacher feedback.

Follow the architectural guidelines described in `docs/architecture.md`.

## 4. General Development Rules

1. Follow Django conventions and best practices.
2. Write clean, readable and maintainable Python code.
3. Use Django ORM for database operations.
4. Use Django Forms for form validation where appropriate.
5. Keep business logic out of views whenever practical.
6. Avoid unnecessary code duplication.
7. Use meaningful names for classes, functions and variables.
8. Add type hints where they improve readability.
9. Handle errors explicitly.
10. Do not introduce unnecessary abstractions.
11. Do not modify unrelated parts of the application.
12. Prefer small, incremental changes over large rewrites.
13. Do not remove existing functionality unless explicitly requested.

## 5. Git Restrictions — CRITICAL

The agent is strictly prohibited from performing ANY Git-related actions.

This is an absolute restriction.

The agent MUST NOT:

- Execute any Git commands, including read-only commands.
- Run `git status`, `git log`, `git diff`, `git branch` or similar commands.
- Execute `git add`, `git commit`, `git push`, `git pull`, `git merge` or `git rebase`.
- Create, switch, delete or modify Git branches.
- Modify Git configuration.
- Modify files inside the `.git` directory.
- Interact with GitHub or other Git hosting services.
- Use Git-related APIs, tools or IDE integrations.
- Attempt to initialize or configure a Git repository.

The agent must not use Git to inspect project history or changes.

The agent may read and modify ordinary project files as required by the task.

If a task appears to require Git operations, explain the limitation and ask the user to perform them manually.

## 6. Security Requirements

Security is a critical part of this application.

The agent MUST:

- Enforce role-based access control.
- Verify permissions on the server side.
- Never trust user-submitted data.
- Validate uploaded files.
- Protect against unauthorized access to other students' submissions.
- Never expose hidden test cases or expected test results to students.
- Never execute student code directly inside the Django application process.
- Never execute untrusted code without isolation and resource limits.

Follow `docs/security.md`.

## 7. Database Rules

- Use Django ORM.
- Use explicit model relationships.
- Use appropriate ForeignKey, OneToOneField and ManyToManyField relationships.
- Define appropriate constraints and indexes.
- Do not store redundant data without a clear reason.
- Do not make destructive schema changes without explicit approval.
- Do not modify existing migrations without explicit approval.

Follow `docs/database.md`.

## 8. Testing Requirements

- Write tests for new functionality.
- Test permission boundaries for all user roles.
- Test form validation and error handling.
- Test business logic independently from views where possible.
- Use pytest and pytest-django.
- Never use real student submissions or production data in tests.
- Do not execute untrusted student code outside an isolated environment.

Follow `docs/testing.md`.

## 9. Development Workflow

For every task:

1. Understand the requested functionality.
2. Inspect the relevant project files.
3. Check the existing architecture and conventions.
4. Identify which files need to be changed.
5. Explain the proposed implementation when the task involves significant architectural changes.
6. Implement the smallest reasonable solution.
7. Run relevant tests and checks when possible.
8. Report modified files and explain the changes.
9. Mention any tests that could not be executed.

Do not claim that a test passed unless it was actually executed successfully.

## 10. Decision-Making Rules

- Do not invent requirements.
- Do not silently change architectural decisions.
- If requirements are ambiguous, ask for clarification.
- If a proposed solution introduces security risks, explain them.
- Prefer the simplest solution that satisfies the requirements.
- Keep documentation synchronized with significant architectural changes.
- Treat the project documentation as the primary source of project-specific requirements.

## 11. Documentation

Before implementing functionality, consult the relevant documentation in `docs/`.

When introducing significant changes, update the corresponding documentation.

Do not create unnecessary documentation files.

## 12. Communication

When completing a task, provide:

1. A short summary of the implementation.
2. A list of modified or created files.
3. An explanation of important technical decisions.
4. Tests executed and their results.
5. Known limitations or remaining work.

Never perform Git operations under any circumstances.
