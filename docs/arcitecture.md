
# CourseHub — System Architecture

## 1. Architecture Overview

CourseHub uses a modular monolithic architecture based on Django.

The application is divided into independent Django apps, each responsible for a specific business domain.

The main architectural principles are:

- Separation of concerns.
- High cohesion within modules.
- Low coupling between modules.
- Reusable business logic.
- Explicit access control.
- Independent automated code execution.

## 2. Django Applications

### accounts

Responsible for:
- User authentication.
- User registration.
- User profiles.
- User roles.
- Access permissions.

A custom user model based on `AbstractUser` must be used.

The user model includes a `role` field.

Supported roles:
- admin
- teacher
- student

Use Django permissions for authorization.

### courses

Responsible for:
- Course creation and management.
- Course information.
- Teacher-course relationships.
- Student enrollment.

Teachers must only manage courses assigned to them.

### assignments

Responsible for:
- Assignment creation.
- Assignment descriptions.
- Assignment topics.
- Assignment deadlines.
- Assignment configuration.
- Assignment visibility.

Assignments belong to courses.

### submissions

Responsible for:
- Student code submissions.
- Uploaded files.
- Submission history.
- Submission status.
- Submission metadata.

Students may have multiple submissions for one assignment.

All submission attempts must be preserved.

### autograding

Responsible for:
- Automated test execution.
- Test result collection.
- Execution status.
- Test reports.

Student code must be executed in an isolated environment outside the Django process.

Docker is the planned isolation mechanism.

The execution environment must have:
- CPU limits.
- Memory limits.
- Execution time limits.
- Restricted network access.
- Restricted filesystem access.

Public and hidden tests must be supported.

Hidden tests must never be exposed to students.

### grading

Responsible for:
- Manual grades.
- Automated grades.
- Teacher comments.
- Final evaluation.
- Grade history where appropriate.

Automated and manual grades must be stored separately.

Teachers can evaluate only submissions belonging to their courses.

## 3. Application Layers

The preferred separation of responsibilities:

- Models — database structure and basic domain behavior.
- Forms — input validation.
- Views — HTTP request handling.
- Services — business logic and workflows.
- Templates — presentation.
- Tests — verification of application behavior.

Avoid placing complex business logic directly inside views.

## 4. Important Business Rules

1. Every student submission belongs to a student and an assignment.
2. A student can submit multiple attempts.
3. Submission history must be preserved.
4. Automated and manual assessment are independent.
5. Teachers can access only their assigned courses.
6. Students can access only their own submissions and results.
7. Administrators have management permissions.
8. Hidden tests are accessible only to the grading system.
9. Code execution must be isolated from the web application.

## 5. Background Processing

Automated code evaluation may take time.

The planned architecture supports asynchronous execution using Celery.

The Django application should create a grading task and track its status without blocking HTTP requests.

Celery integration can be introduced in a later development stage.

## 6. Architectural Constraints

- Keep the application modular.
- Avoid unnecessary microservices.
- Do not introduce a separate service unless there is a clear technical reason.
- Do not execute student code inside Django workers.
- Do not couple the grading engine directly to HTTP views.
