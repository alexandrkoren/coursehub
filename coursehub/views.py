"""Базовые представления проекта CourseHub."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect


def home(request: HttpRequest) -> HttpResponse:
    """Перенаправляет с корня сайта на список курсов."""
    return redirect('courses:index')
