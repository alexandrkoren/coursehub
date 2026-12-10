"""Модели приложения accounts: пользователи и их роли."""

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Пользователь системы с ролью, определяющей его права доступа."""

    class Role(models.TextChoices):
        ADMIN = 'admin', 'Администратор'
        TEACHER = 'teacher', 'Преподаватель'
        STUDENT = 'student', 'Студент'

    role = models.CharField(
        max_length=16,
        choices=Role.choices,
        default=Role.STUDENT,
        db_index=True,
        verbose_name='роль',
    )

    def __str__(self) -> str:
        return f'{self.username} ({self.get_role_display()})'
