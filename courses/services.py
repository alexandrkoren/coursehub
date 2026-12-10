"""Сервисы приложения courses: права доступа и операции над лекциями."""

from django.core.exceptions import PermissionDenied

from accounts.models import User

from .models import Course, Lecture


def can_manage_course(user, course: Course | None = None) -> bool:
    """Управлять курсами может только администратор.

    Параметр course принимается для единообразного вызова из объектных проверок
    и намеренно не влияет на результат: отдельных правил для конкретного курса нет.
    """
    return user.is_authenticated and user.is_admin


def can_manage_lectures(user, course: Course) -> bool:
    """Лекции ведёт администратор или преподаватель, закреплённый за курсом.

    Если у курса нет преподавателя, добавлять лекции может только администратор.
    """
    if not user.is_authenticated:
        return False
    if user.is_admin:
        return True
    return user.role == User.Role.TEACHER and course.teacher_id == user.pk


def can_view_course(user, course: Course | None = None) -> bool:
    """Курс и его лекции доступны любому аутентифицированному пользователю."""
    return user.is_authenticated


def create_lecture(
    user,
    course: Course,
    *,
    title: str,
    content: str,
    order: int = 0,
) -> Lecture:
    """Создаёт лекцию курса от имени пользователя с проверкой прав."""
    _ensure_can_manage_lectures(user, course)
    return Lecture.objects.create(
        course=course,
        title=title,
        content=content,
        order=order,
    )


def update_lecture(
    user,
    lecture: Lecture,
    *,
    title: str,
    content: str,
    order: int = 0,
) -> Lecture:
    """Обновляет лекцию, проверяя права пользователя на её курс."""
    _ensure_can_manage_lectures(user, lecture.course)
    lecture.title = title
    lecture.content = content
    lecture.order = order
    lecture.save()
    return lecture


def delete_lecture(user, lecture: Lecture) -> None:
    """Удаляет лекцию, проверяя права пользователя на её курс."""
    _ensure_can_manage_lectures(user, lecture.course)
    lecture.delete()


def _ensure_can_manage_lectures(user, course: Course) -> None:
    """Прерывает операцию, если пользователь не вправе вести лекции курса."""
    if not can_manage_lectures(user, course):
        raise PermissionDenied(
            'Недостаточно прав для управления лекциями этого курса.'
        )
