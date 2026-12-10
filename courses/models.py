"""Модели приложения courses: курсы и лекции."""

from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse
from django.utils.text import get_valid_filename

from accounts.models import User

# Расширения, которые разрешено прикреплять к лекции: PDF и текстовые файлы.
LECTURE_DOCUMENT_EXTENSIONS: tuple[str, ...] = (
    '.pdf',
    '.md',
    '.markdown',
    '.txt',
    '.rst',
)
LECTURE_DOCUMENT_MAX_SIZE = 5 * 1024 * 1024  # 5 МБ

_LECTURE_DOCUMENT_EXTENSIONS_ERROR = (
    'Допустимы только файлы форматов: pdf, md, markdown, txt, rst.'
)
_LECTURE_DOCUMENT_EMPTY_ERROR = 'Файл пустой.'
_LECTURE_DOCUMENT_SIZE_ERROR = (
    'Размер документа не должен превышать '
    f'{LECTURE_DOCUMENT_MAX_SIZE // (1024 * 1024)} МБ.'
)


def lecture_document_upload_to(instance: 'Lecture', filename: str) -> str:
    """Возвращает безопасный путь загрузки документа лекции.

    Из присланного имени берётся только basename (защита от path traversal),
    затем имя очищается `get_valid_filename`. Файлы раскладываются по курсам,
    а совпадения имён storage разрешает сам.
    """
    return f'lectures/{instance.course_id}/{get_valid_filename(Path(filename).name)}'


def validate_lecture_document(value) -> None:
    """Проверяет расширение и размер загружаемого документа лекции.

    MIME-тип, присланный клиентом, не используется: он недоверенный. Пустое
    значение допустимо — документ у лекции необязателен. Файл нулевого размера
    обычно отсекает сама форма поля (`allow_empty_file=False`), но проверка
    остаётся и здесь: она закрывает пути без формы, например `full_clean()`
    на объекте.
    """
    if not value:
        return
    if Path(value.name).suffix.lower() not in LECTURE_DOCUMENT_EXTENSIONS:
        raise ValidationError(_LECTURE_DOCUMENT_EXTENSIONS_ERROR)
    if value.size == 0:
        raise ValidationError(_LECTURE_DOCUMENT_EMPTY_ERROR)
    if value.size > LECTURE_DOCUMENT_MAX_SIZE:
        raise ValidationError(_LECTURE_DOCUMENT_SIZE_ERROR)


class Course(models.Model):
    """Учебный курс платформы.

    За курсом может быть закреплён один преподаватель. Если преподавателя нет,
    лекции курса ведёт администратор.
    """

    title = models.CharField(max_length=200, verbose_name='название')
    description = models.TextField(blank=True, verbose_name='описание')
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='courses',
        limit_choices_to={'role': User.Role.TEACHER},
        verbose_name='преподаватель',
    )
    students = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        through='CourseEnrollment',
        related_name='enrolled_courses',
        blank=True,
        verbose_name='студенты',
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
        verbose_name='создан',
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name='обновлён')

    class Meta:
        ordering = ('title',)
        verbose_name = 'курс'
        verbose_name_plural = 'курсы'

    def clean(self) -> None:
        """Проверяет, что за курсом закреплён пользователь с ролью преподавателя."""
        super().clean()
        if self.teacher_id is not None and self.teacher.role != User.Role.TEACHER:
            raise ValidationError(
                {
                    'teacher': (
                        'Преподавателем курса может быть только пользователь '
                        'с ролью «Преподаватель».'
                    )
                }
            )

    def __str__(self) -> str:
        return self.title

    def get_absolute_url(self) -> str:
        """Возвращает страницу курса."""
        return reverse('courses:detail', args=[self.pk])


class CourseEnrollment(models.Model):
    """Запись студента на курс.

    Связь курсов и студентов — many-to-many через эту модель: она запрещает
    дубли и оставляет место для атрибутов записи (даты, статуса).
    """

    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name='enrollments',
        verbose_name='курс',
    )
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='enrollments',
        limit_choices_to={'role': User.Role.STUDENT},
        verbose_name='студент',
    )
    created_at = models.DateTimeField(
        auto_now_add=True,
        db_index=True,
        verbose_name='записан',
    )

    class Meta:
        ordering = ('-created_at',)
        verbose_name = 'запись на курс'
        verbose_name_plural = 'записи на курсы'
        constraints = (
            models.UniqueConstraint(
                fields=('course', 'student'),
                name='unique_course_enrollment',
                violation_error_message='Студент уже записан на курс.',
            ),
        )

    def __str__(self) -> str:
        return f'{self.student.username} — {self.course.title}'


class Lecture(models.Model):
    """Лекция, относящаяся к конкретному курсу."""

    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name='lectures',
        verbose_name='курс',
    )
    title = models.CharField(max_length=200, verbose_name='тема')
    content = models.TextField(verbose_name='содержание')
    document = models.FileField(
        upload_to=lecture_document_upload_to,
        validators=[validate_lecture_document],
        blank=True,
        verbose_name='документ',
    )
    order = models.PositiveIntegerField(default=0, verbose_name='порядок')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='создана')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='обновлена')

    class Meta:
        ordering = ('order', 'created_at')
        verbose_name = 'лекция'
        verbose_name_plural = 'лекции'

    def __str__(self) -> str:
        return f'{self.course.title}: {self.title}'
