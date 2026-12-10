"""Регистрация моделей приложения courses в админке."""

from django.contrib import admin

from .models import Course, CourseEnrollment, Lecture, Quiz, QuizAttempt, QuizVariant


class CourseEnrollmentInline(admin.TabularInline):
    """Записи на курс в карточке курса."""

    model = CourseEnrollment
    extra = 0
    autocomplete_fields = ('student',)


@admin.register(CourseEnrollment)
class CourseEnrollmentAdmin(admin.ModelAdmin):
    """Админка записей на курсы."""

    list_display = ('course', 'student', 'created_at')
    list_filter = ('course',)
    search_fields = ('course__title', 'student__username')
    autocomplete_fields = ('course', 'student')
    readonly_fields = ('created_at',)


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    """Админка курсов."""

    list_display = ('title', 'teacher', 'created_at')
    list_filter = ('teacher',)
    search_fields = ('title', 'description')
    autocomplete_fields = ('teacher',)
    readonly_fields = ('created_at', 'updated_at')
    inlines = (CourseEnrollmentInline,)


@admin.register(Lecture)
class LectureAdmin(admin.ModelAdmin):
    """Админка лекций."""

    list_display = ('title', 'course', 'order', 'created_at')
    list_filter = ('course',)
    search_fields = ('title', 'content')
    autocomplete_fields = ('course',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(Quiz)
class QuizAdmin(admin.ModelAdmin):
    """Админка контрольных работ."""

    list_display = ('title', 'course', 'question_count', 'created_at')
    list_filter = ('course',)
    search_fields = ('title',)
    autocomplete_fields = ('course',)
    filter_horizontal = ('lectures',)
    readonly_fields = ('created_at', 'updated_at')


@admin.register(QuizVariant)
class QuizVariantAdmin(admin.ModelAdmin):
    """Админка вариантов контрольных работ."""

    list_display = ('quiz', 'number', 'created_at')
    list_filter = ('quiz',)
    search_fields = ('quiz__title',)
    autocomplete_fields = ('quiz',)
    readonly_fields = ('questions', 'created_at')


@admin.register(QuizAttempt)
class QuizAttemptAdmin(admin.ModelAdmin):
    """Админка попыток прохождения контрольных работ."""

    list_display = ('quiz', 'student', 'score', 'max_score', 'created_at')
    list_filter = ('quiz',)
    search_fields = ('student__username', 'quiz__title')
    autocomplete_fields = ('quiz', 'student')
    readonly_fields = ('answers', 'score', 'max_score', 'created_at')
