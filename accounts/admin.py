from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.core.exceptions import PermissionDenied
from django.db.models import QuerySet
from django.http import HttpRequest

from .models import User
from .services import assign_role


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Админка пользователей с управлением ролями.

    Флаг is_staff вручную не редактируется: он вычисляется из роли в
    User.save(), поэтому вынесен в readonly_fields. Для не-суперпользователей
    дополнительно запрещено менять is_superuser, чтобы администратор не мог
    выдать себе неограниченные права.
    """

    list_display = (*BaseUserAdmin.list_display, 'role')
    list_filter = (*BaseUserAdmin.list_filter, 'role')
    search_fields = ('username', 'email', 'first_name', 'last_name')
    ordering = ('username',)
    # is_staff не редактируется вручную: флаг доступа вычисляется из роли
    # в User.save(), второй источник истины не нужен.
    readonly_fields = ('is_staff',)
    fieldsets = (
        *BaseUserAdmin.fieldsets,
        ('Роль', {'fields': ('role',)}),
    )
    add_fieldsets = (
        *BaseUserAdmin.add_fieldsets,
        ('Роль', {'fields': ('email', 'role')}),
    )
    actions = ('make_teacher', 'make_student')

    def get_readonly_fields(self, request, obj=None):
        readonly = super().get_readonly_fields(request, obj)
        if not request.user.is_superuser:
            readonly = (*readonly, 'is_superuser')
        return readonly

    @admin.action(description='Назначить преподавателем')
    def make_teacher(self, request: HttpRequest, queryset: QuerySet[User]) -> None:
        """Массово назначает роль преподавателя."""
        self._assign_role(request, queryset, User.Role.TEACHER, 'преподавателем')

    @admin.action(description='Назначить студентом')
    def make_student(self, request: HttpRequest, queryset: QuerySet[User]) -> None:
        """Массово возвращает роль студента."""
        self._assign_role(request, queryset, User.Role.STUDENT, 'студентом')

    def _assign_role(
        self,
        request: HttpRequest,
        queryset: QuerySet[User],
        role: str,
        role_label: str,
    ) -> None:
        """Применяет сервис смены роли и сообщает результат в админке."""
        if not request.user.has_admin_access:
            raise PermissionDenied

        changed, skipped = assign_role(queryset, role)
        if changed:
            self.message_user(
                request,
                f'Назначено {role_label}: {changed}. Пропущено: {skipped}.',
                messages.SUCCESS,
            )
        else:
            self.message_user(
                request,
                f'Роли не изменены. Пропущено: {skipped}.',
                messages.WARNING,
            )

