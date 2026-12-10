# CourseHub

Учебная платформа (Django) для управления курсами, выдачи заданий по программированию,
сбора студенческих решений и их проверки.

## Стек

- Python, Django 6.1
- SQLite (Django ORM)
- Django Templates + Bootstrap 5 (CDN)
- pytest, pytest-django

## Установка

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
```

## Запуск

```powershell
python manage.py runserver
```

Роуты:

- `/` — главная страница (заглушка с информацией о проекте)
- `/accounts/login/` — вход
- `/accounts/signup/` — регистрация (создаёт только роль `student`)
- `/admin/` — панель администратора: доступен пользователям с ролью «Администратор»
  и суперпользователям; роль выдаётся через карточку пользователя или массовыми
  действиями «Назначить преподавателем» / «Назначить студентом»

## Тесты

```powershell
python -m pytest
```

## Структура

- `coursehub/` — настройки и корневые маршруты проекта
- `accounts/` — пользователи (кастомная модель `User` с ролью) и аутентификация
- `templates/` — общие шаблоны проекта
- `tests/` — тесты
- `docs/` — проектная документация
