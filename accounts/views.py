"""Представления приложения accounts."""

from django.contrib.auth import login
from django.contrib.auth.views import LoginView
from django.http import HttpResponse
from django.urls import reverse_lazy
from django.views.generic import CreateView

from .forms import SignInForm, SignUpForm


class SignUpView(CreateView):
    """Регистрация нового пользователя с автоматическим входом в систему."""

    form_class = SignUpForm
    template_name = 'accounts/signup.html'
    success_url = reverse_lazy('home')

    def form_valid(self, form: SignUpForm) -> HttpResponse:
        response = super().form_valid(form)
        login(self.request, self.object)
        return response


class SignInView(LoginView):
    """Вход по имени пользователя и паролю."""

    template_name = 'accounts/login.html'
    authentication_form = SignInForm

