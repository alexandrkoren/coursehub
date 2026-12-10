"""Регистрация моделей приложения courses в админке."""

from django.contrib import admin

from .models import Course, Lecture


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    """Админка курсов."""

    list_display = ('title', 'teacher', 'created_at')
    list_filter = ('teacher',)
    search_fields = ('title', 'description')
    autocomplete_fields = ('teacher',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(Lecture)
class LectureAdmin(admin.ModelAdmin):
    """Админка лекций."""

    list_display = ('title', 'course', 'order', 'created_at')
    list_filter = ('course',)
    search_fields = ('title', 'content')
    autocomplete_fields = ('course',)
    readonly_fields = ('created_at', 'updated_at')
