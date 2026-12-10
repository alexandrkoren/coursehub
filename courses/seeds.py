"""Демонстрационные данные CourseHub для локальной разработки.

Логины, названия курсов и распределение преподавателей заданы константами
модуля, чтобы команда `seed_demo` и тесты опирались на один источник данных.
"""

from django.db import transaction

from accounts.models import User

from .models import Course

SEED_PASSWORD_DEFAULT = 'SeedPass123!'

# (username, first_name, last_name)
SEED_STUDENTS: tuple[tuple[str, str, str], ...] = (
    ('student_01', 'Анна', 'Кузнецова'),
    ('student_02', 'Борис', 'Морозов'),
    ('student_03', 'Вера', 'Соколова'),
    ('student_04', 'Глеб', 'Новиков'),
    ('student_05', 'Дарья', 'Егорова'),
    ('student_06', 'Егор', 'Лебедев'),
    ('student_07', 'Жанна', 'Орлова'),
    ('student_08', 'Игорь', 'Волков'),
    ('student_09', 'Ксения', 'Зайцева'),
    ('student_10', 'Лев', 'Медведев'),
)

SEED_TEACHERS: tuple[tuple[str, str, str], ...] = (
    ('teacher_ivanov', 'Иван', 'Иванов'),
    ('teacher_petrova', 'Мария', 'Петрова'),
    ('teacher_smirnov', 'Сергей', 'Смирнов'),
)

# (title, description, teacher_username | None)
SEED_COURSES: tuple[tuple[str, str, str | None], ...] = (
    (
        'Основы Python',
        'Синтаксис, типы данных, функции и модули стандартной библиотеки Python.',
        'teacher_ivanov',
    ),
    (
        'Веб-разработка на Django',
        'Устройство Django: модели, представления, шаблоны, формы и маршруты.',
        'teacher_petrova',
    ),
    (
        'Алгоритмы и структуры данных',
        'Асимптотика, сортировки, поиск, списки, деревья и графы.',
        'teacher_smirnov',
    ),
    (
        'Базы данных и SQL',
        'Реляционная модель, язык SQL, индексы, транзакции и нормализация.',
        None,
    ),
    (
        'Тестирование и качество кода',
        'Модульные тесты, pytest, покрытие, рефакторинг и код-ревью.',
        None,
    ),
)


def seed_demo_data(*, password: str = SEED_PASSWORD_DEFAULT) -> dict[str, int]:
    """Создаёт демонстрационных студентов, преподавателей и курсы.

    Функция идемпотентна: повторный запуск не создаёт дубликатов, а уже
    существующие записи не изменяются. Возвращает счётчики созданных
    и найденных записей.
    """
    counters = {
        'students_created': 0,
        'students_existing': 0,
        'teachers_created': 0,
        'teachers_existing': 0,
        'courses_created': 0,
        'courses_existing': 0,
    }

    with transaction.atomic():
        teachers = {}
        for username, first_name, last_name in SEED_TEACHERS:
            teacher, created = _ensure_user(
                username=username,
                first_name=first_name,
                last_name=last_name,
                role=User.Role.TEACHER,
                password=password,
            )
            teachers[username] = teacher
            key = 'teachers_created' if created else 'teachers_existing'
            counters[key] += 1

        for username, first_name, last_name in SEED_STUDENTS:
            _, created = _ensure_user(
                username=username,
                first_name=first_name,
                last_name=last_name,
                role=User.Role.STUDENT,
                password=password,
            )
            key = 'students_created' if created else 'students_existing'
            counters[key] += 1

        for title, description, teacher_username in SEED_COURSES:
            teacher = teachers.get(teacher_username) if teacher_username else None
            _, created = _ensure_course(
                title=title,
                description=description,
                teacher=teacher,
            )
            key = 'courses_created' if created else 'courses_existing'
            counters[key] += 1

    return counters


def clear_seed_data() -> dict[str, int]:
    """Удаляет только данные сидов: их пользователей и их курсы.

    Посторонние пользователи и курсы не затрагиваются. Удаление курса каскадно
    удаляет его лекции, поэтому лекции, добавленные в сид-курсы вручную, тоже
    будут удалены. Курсы удаляются первыми, чтобы не оставлять курсы без
    преподавателя из-за `on_delete=SET_NULL`.
    """
    course_titles = [title for title, _, _ in SEED_COURSES]
    usernames = [username for username, _, _ in SEED_STUDENTS]
    usernames += [username for username, _, _ in SEED_TEACHERS]

    with transaction.atomic():
        courses = Course.objects.filter(title__in=course_titles)
        courses_deleted = courses.count()
        courses.delete()

        users = User.objects.filter(username__in=usernames)
        users_deleted = users.count()
        users.delete()

    return {
        'courses_deleted': courses_deleted,
        'users_deleted': users_deleted,
    }


def _ensure_user(
    *,
    username: str,
    first_name: str,
    last_name: str,
    role: str,
    password: str,
) -> tuple[User, bool]:
    """Возвращает пользователя и признак того, что он создан сейчас.

    Пароль не передаётся в `defaults`: `get_or_create` создаёт объект через
    `QuerySet.create`, минуя хеширование, поэтому пароль выставляется отдельно
    через `set_password`. Флаг `is_staff` не передаётся никогда — он
    вычисляется в `User.save()` из роли.
    """
    user, created = User.objects.get_or_create(
        username=username,
        defaults={
            'role': role,
            'first_name': first_name,
            'last_name': last_name,
            'email': f'{username}@example.com',
        },
    )
    if created:
        user.set_password(password)
        user.save(update_fields=['password'])
    return user, created


def _ensure_course(
    *,
    title: str,
    description: str,
    teacher: User | None,
) -> tuple[Course, bool]:
    """Возвращает курс и признак того, что он создан сейчас.

    Курс ищется по названию, и существующий курс не перезаписывается.
    `Course.title` не уникален: если в базе окажутся два курса с одинаковым
    названием, `get_or_create` поднимет `MultipleObjectsReturned` — это
    осознанно, неоднозначность лучше показать, чем молча выбрать один курс.
    """
    return Course.objects.get_or_create(
        title=title,
        defaults={
            'description': description,
            'teacher': teacher,
        },
    )
