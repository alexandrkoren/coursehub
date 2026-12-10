from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Админка пользователей с поддержкой ролей."""

    list_display = (*BaseUserAdmin.list_display, 'role')
    list_filter = (*BaseUserAdmin.list_filter, 'role')
    fieldsets = (
        *BaseUserAdmin.fieldsets,
        ('Роль', {'fields': ('role',)}),
    )
    add_fieldsets = (
        *BaseUserAdmin.add_fieldsets,
        ('Роль', {'fields': ('email', 'role')}),
    )
