"""Формы приложения accounts."""

from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from .models import User

_FORM_CONTROL_CLASS = 'form-control'


class SignInForm(AuthenticationForm):
    """Форма входа с русскими подписями и Bootstrap-стилями."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'Имя пользователя'
        self.fields['password'].label = 'Пароль'
        for field in self.fields.values():
            field.widget.attrs['class'] = _FORM_CONTROL_CLASS


class SignUpForm(UserCreationForm):
    """Форма самостоятельной регистрации.

    Роль в форму не передаётся: самостоятельно зарегистрироваться можно
    только студентом, преподавателей и администраторов создаёт администратор.
    """

    email = forms.EmailField(label='Электронная почта', required=True)

    class Meta:
        model = User
        fields = ('username', 'email')

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.fields['username'].label = 'Имя пользователя'
        self.fields['username'].help_text = (
            'Обязательное поле. Не более 150 символов. '
            'Только буквы, цифры и символы @/./+/-/_.'
        )
        self.fields['password1'].label = 'Пароль'
        self.fields['password1'].help_text = (
            'Пароль не должен быть слишком простым и не может состоять только из цифр.'
        )
        self.fields['password2'].label = 'Подтверждение пароля'
        self.fields['password2'].help_text = 'Введите пароль ещё раз для подтверждения.'
        for field in self.fields.values():
            field.widget.attrs['class'] = _FORM_CONTROL_CLASS

    def clean_email(self) -> str:
        """Не разрешает регистрацию на уже занятый адрес электронной почты."""
        email = self.cleaned_data['email'].strip()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                'Пользователь с таким адресом электронной почты уже зарегистрирован.'
            )
        return email
