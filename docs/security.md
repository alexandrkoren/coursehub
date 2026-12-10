
# CourseHub — Security Requirements

## 1. General Principles

Security must be considered in every part of the application.

Never trust user input, uploaded files or client-side validation.

All security-critical operations must be validated on the server side.

## 2. Authentication and Authorization

- Use Django authentication.
- Use Django permissions and role-based access control.
- Every protected view must verify user permissions.
- Never rely only on frontend restrictions.
- Students must not access other students' submissions.
- Teachers must only access their assigned courses.
- Administrative operations must be restricted to authorized users.

## 3. File Upload Security

Student submissions are untrusted input.

Requirements:
- Validate file extensions.
- Validate file sizes.
- Do not trust MIME types provided by clients.
- Generate safe internal filenames.
- Prevent path traversal.
- Do not allow uploaded files to overwrite application files.
- Store uploads separately from executable application code.
- Do not expose private uploads through unrestricted public URLs.

## 4. Student Code Execution

CRITICAL: Never execute student code directly inside the Django process.

Student code must run in an isolated execution environment.

Docker is the planned isolation technology.

The execution environment must implement:

- CPU limits.
- Memory limits.
- Execution time limits.
- Restricted network access.
- Restricted filesystem access.
- Non-privileged execution.
- No access to application secrets.
- No access to database credentials.
- No access to the Docker socket.
- No access to the host filesystem beyond explicitly provided files.

Use disposable execution environments whenever possible.

Destroy the execution environment after the task finishes.

## 5. Hidden Tests

Hidden tests are confidential.

- Students must not be able to download hidden tests.
- Students must not be able to inspect hidden test files.
- Hidden test source code must not appear in API responses.
- Error reports must not disclose hidden test implementation.
- Students may receive summarized test results.

Only the grading system should have access to hidden tests.

## 6. Database Security

- Use Django ORM.
- Never construct SQL queries using untrusted string concatenation.
- Keep credentials in environment variables.
- Never commit secrets or passwords into source code.
- Use appropriate database permissions.

## 7. Web Security

Follow Django security recommendations.

Pay particular attention to:
- CSRF protection.
- XSS prevention.
- SQL injection prevention.
- Secure session handling.
- Authentication and authorization.
- Secure file downloads.
- Rate limiting where appropriate.

## 8. Error Handling

Never expose:
- Stack traces to ordinary users.
- Database credentials.
- Internal filesystem paths.
- Environment variables.
- Hidden test implementation.
- Internal infrastructure details.

Log errors securely.

## 9. Security Decision Rule

If a requested implementation introduces a security vulnerability, do not implement it silently.

Explain the risk and propose a safer alternative.
