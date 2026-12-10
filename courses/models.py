"""Модели приложения courses: курсы и лекции."""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.urls import reverse

from accounts.models import User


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
    order = models.PositiveIntegerField(default=0, verbose_name='порядок')
    created_at = models.DateTimeField(auto_now_add=True, verbose_name='создана')
    updated_at = models.DateTimeField(auto_now=True, verbose_name='обновлена')

    class Meta:
        ordering = ('order', 'created_at')
        verbose_name = 'лекция'
        verbose_name_plural = 'лекции'

    def __str__(self) -> str:
        return f'{self.course.title}: {self.title}'
