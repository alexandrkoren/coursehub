"""Базовые представления проекта CourseHub."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render


def home(request: HttpRequest) -> HttpResponse:
    """Заглушка главной страницы с информацией о проекте."""
    return render(request, 'home.html')
