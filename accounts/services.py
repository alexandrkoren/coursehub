"""Сервисы приложения accounts: операции над пользователями и их ролями."""

from collections.abc import Iterable

from .models import User


def assign_role(users: Iterable[User], role: str) -> tuple[int, int]:
    """Назначает роль перечисленным пользователям.

    Пользователи с ролью администратора пропускаются: их роль меняется только
    вручную через карточку пользователя, чтобы нельзя было случайно лишить
    доступ единственного администратора.

    Возвращает кортеж (изменено, пропущено).
    """
    if role not in {value for value, _ in User.Role.choices}:
        raise ValueError(f'Неизвестная роль: {role}')

    changed = 0
    skipped = 0
    for user in users:
        if user.is_admin or user.role == role:
            skipped += 1
            continue
        user.role = role
        user.save()
        changed += 1
    return changed, skipped
