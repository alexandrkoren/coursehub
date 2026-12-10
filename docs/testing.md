
# CourseHub — Testing Guidelines

## 1. Testing Framework

Use:
- pytest
- pytest-django

## 2. Testing Principles

- Every new business feature should have tests.
- Tests must be independent.
- Tests must not depend on execution order.
- Use fixtures for reusable test data.
- Use Django test database.
- Do not use production data.

## 3. Required Test Categories

### Models
- Model creation.
- Field validation.
- Relationships.
- Database constraints.

### Authentication
- Registration.
- Login.
- Logout.
- Invalid credentials.

### Authorization
- Admin permissions.
- Teacher permissions.
- Student permissions.
- Unauthorized access attempts.

### Courses
- Course creation.
- Teacher assignment.
- Student enrollment.
- Course access restrictions.

### Assignments
- Assignment creation.
- Assignment editing.
- Assignment visibility.
- Deadline validation.

### Submissions
- File upload validation.
- Multiple submission attempts.
- Submission ownership.
- Submission history.

### Automated Grading
- Execution status.
- Test results.
- Time limits.
- Resource limits.
- Execution failures.
- Hidden test confidentiality.

### Manual Grading
- Grade creation.
- Grade validation.
- Teacher comments.
- Teacher-course restrictions.

## 4. Test Organization

Prefer the following structure:

tests/
    conftest.py
    test_accounts.py
    test_courses.py
    test_assignments.py
    test_submissions.py
    test_autograding.py
    test_grading.py

Tests may also be organized inside individual Django apps if this better matches the existing project structure.

## 5. Test Execution

Run relevant tests using pytest.

Example:

pytest

Run a specific test module:

pytest tests/test_accounts.py

Do not claim tests passed unless they were actually executed.
