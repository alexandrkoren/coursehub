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

    @property
    def is_admin(self) -> bool:
        """Признак роли администратора."""
        return self.role == self.Role.ADMIN

    @property
    def has_admin_access(self) -> bool:
        """Доступ в /admin/: роль администратора или флаг суперпользователя."""
        return self.is_admin or self.is_superuser

    def has_perm(self, perm: str, obj=None) -> bool:
        """Администратор обладает всеми правами, остальные — по permission-backend."""
        if self.is_active and self.has_admin_access:
            return True
        return super().has_perm(perm, obj)

    def has_module_perms(self, app_label: str) -> bool:
        """Администратор имеет доступ ко всем разделам админки."""
        if self.is_active and self.has_admin_access:
            return True
        return super().has_module_perms(app_label)

    def save(self, *args, **kwargs) -> None:
        """Синхронизирует флаг доступа в админку с ролью.

        Доступ в /admin/ определяется ролью администратора или флагом
        суперпользователя, поэтому is_staff вычисляется при каждом сохранении
        и не может разойтись с ролью.
        """
        self.is_staff = self.has_admin_access
        update_fields = kwargs.get('update_fields')
        if update_fields is not None:
            kwargs['update_fields'] = {*update_fields, 'is_staff'}
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f'{self.username} ({self.get_role_display()})'
