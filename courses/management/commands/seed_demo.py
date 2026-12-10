"""Management-команда для загрузки демонстрационных данных.

Команда — тонкая обёртка: вся логика создания данных живёт в `courses/seeds.py`.
"""

from django.core.management.base import BaseCommand, CommandError

from courses.seeds import SEED_PASSWORD_DEFAULT, clear_seed_data, seed_demo_data


class Command(BaseCommand):
    """Создаёт демонстрационные данные: студентов, преподавателей и курсы."""

    help = (
        'Создаёт демонстрационные данные: 10 студентов, 3 преподавателя и 5 курсов.'
    )

    def add_arguments(self, parser) -> None:
        """Добавляет параметры командной строки."""
        parser.add_argument(
            '--password',
            default=SEED_PASSWORD_DEFAULT,
            help=(
                'Пароль для создаваемых пользователей. '
                f'По умолчанию: {SEED_PASSWORD_DEFAULT}'
            ),
        )
        parser.add_argument(
            '--clear',
            action='store_true',
            help=(
                'Перед созданием удалить данные прошлых запусков сидов '
                '(их пользователей и курсы вместе с лекциями).'
            ),
        )

    def handle(self, *args, **options) -> None:
        """Выполняет команду."""
        password = options['password']
        if not password.strip():
            raise CommandError('Пароль не может быть пустым.')

        if options['clear']:
            removed = clear_seed_data()
            self.stdout.write(
                'Удалено: курсов — {courses_deleted}, '
                'пользователей — {users_deleted}.'.format(**removed)
            )

        created = seed_demo_data(password=password)

        self.stdout.write(
            self.style.SUCCESS(
                'Создано: студентов — {students_created}, '
                'преподавателей — {teachers_created}, '
                'курсов — {courses_created}.'.format(**created)
            )
        )
        self.stdout.write(
            'Уже существовало: студентов — {students_existing}, '
            'преподавателей — {teachers_existing}, '
            'курсов — {courses_existing}.'.format(**created)
        )
        self.stdout.write(f'Пароль пользователей: {password}')
        self.stdout.write(
            self.style.WARNING(
                'Демонстрационные данные предназначены только '
                'для локальной разработки.'
            )
        )
