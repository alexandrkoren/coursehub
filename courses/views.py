"""Представления приложения courses: курсы и лекции.

Проверка прав выполняется на сервере через сервисы приложения, а вьюхи лишь
вызывают сервис и рендерят шаблон.
"""

import logging
from pathlib import Path

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Exists, OuterRef, Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    UpdateView,
)

from . import ai
from .forms import CourseForm, LectureForm, QuizForm
from .models import (
    Course,
    CourseEnrollment,
    Lecture,
    Quiz,
    QuizAttempt,
    QuizVariant,
    validate_lecture_document,
)
from .services import (
    QuizGenerationError,
    QuizUnavailableError,
    can_enroll,
    can_manage_course,
    can_manage_lectures,
    can_view_course,
    create_lecture,
    create_quiz,
    delete_lecture,
    delete_quiz,
    enroll_student,
    generate_quiz_variants,
    is_enrolled,
    pick_quiz_variant,
    take_quiz,
    unenroll_student,
    update_lecture,
)

logger = logging.getLogger(__name__)


class CourseAdminRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Допускает к управлению курсами только администратора.

    Анонимный пользователь перенаправляется на страницу входа, а вошедший
    пользователь без прав получает 403.
    """

    raise_exception = True

    def test_func(self) -> bool:
        """Проверяет право пользователя управлять курсами."""
        return can_manage_course(self.request.user)


class LectureManagementMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Допускает к управлению лекциями администратора и преподавателя курса."""

    raise_exception = True

    def test_func(self) -> bool:
        """Проверяет право пользователя вести лекции курса."""
        return can_manage_lectures(self.request.user, self._resolve_course())

    def get_course(self) -> Course:
        """Возвращает курс, к которому относится выполняемое действие."""
        raise NotImplementedError

    def get_success_url(self) -> str:
        """Возвращает страницу курса после успешного действия."""
        return reverse('courses:detail', args=[self._resolve_course().pk])

    def _resolve_course(self) -> Course:
        """Кэширует курс: он не запрашивается повторно и не теряется после удаления."""
        if not hasattr(self, '_course'):
            self._course = self.get_course()
        return self._course


class CourseIndexView(LoginRequiredMixin, ListView):
    """Список всех курсов с краткой информацией."""

    model = Course
    template_name = 'courses/index.html'
    context_object_name = 'courses'

    def get_queryset(self):
        """Возвращает курсы со счётчиками и признаком записи студента.

        Оба `Count` считаются с `distinct=True`: без этого два соединения
        перемножают строки и счётчики завышаются.
        """
        return (
            Course.objects.select_related('teacher')
            .annotate(
                lectures_count=Count('lectures', distinct=True),
                students_count=Count('students', distinct=True),
                is_enrolled=Exists(
                    CourseEnrollment.objects.filter(
                        course=OuterRef('pk'),
                        student=self.request.user,
                    )
                ),
            )
        )

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        context['can_enroll'] = can_enroll(self.request.user)
        return context


class CourseDetailView(LoginRequiredMixin, DetailView):
    """Страница курса с его лекциями."""

    model = Course
    template_name = 'courses/course_detail.html'
    context_object_name = 'course'

    def get_queryset(self):
        """Подгружает преподавателя и лекции курса одним набором запросов."""
        return Course.objects.select_related('teacher').prefetch_related('lectures')

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        context['can_manage_course'] = can_manage_course(
            self.request.user,
            self.object,
        )
        context['can_manage_lectures'] = can_manage_lectures(
            self.request.user,
            self.object,
        )
        context['students_count'] = self.object.students.count()
        context['is_enrolled'] = is_enrolled(self.request.user, self.object)
        context['can_enroll'] = can_enroll(self.request.user)
        quizzes = self.object.quizzes.annotate(
            variants_count=Count('variants', distinct=True),
            attempts_count=Count('attempts', distinct=True),
        )
        attempts = {
            attempt.quiz_id: attempt
            for attempt in QuizAttempt.objects.filter(
                student=self.request.user,
                quiz__course=self.object,
            )
        }
        context['quiz_rows'] = [
            {'quiz': quiz, 'attempt': attempts.get(quiz.pk)}
            for quiz in quizzes
        ]
        return context


class CourseCreateView(CourseAdminRequiredMixin, CreateView):
    """Создание курса, доступное только администратору."""

    model = Course
    form_class = CourseForm
    template_name = 'courses/course_form.html'

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        context['title'] = 'Новый курс'
        context['cancel_url'] = reverse('courses:index')
        return context

    def form_valid(self, form) -> HttpResponse:
        response = super().form_valid(form)
        messages.success(self.request, 'Курс создан.')
        return response

    def get_success_url(self) -> str:
        return reverse('courses:detail', args=[self.object.pk])


class CourseUpdateView(CourseAdminRequiredMixin, UpdateView):
    """Редактирование курса, доступное только администратору."""

    model = Course
    form_class = CourseForm
    template_name = 'courses/course_form.html'

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        context['title'] = 'Редактирование курса'
        context['cancel_url'] = self.object.get_absolute_url()
        return context

    def form_valid(self, form) -> HttpResponse:
        response = super().form_valid(form)
        messages.success(self.request, 'Курс обновлён.')
        return response

    def get_success_url(self) -> str:
        return reverse('courses:detail', args=[self.object.pk])


class CourseDeleteView(CourseAdminRequiredMixin, DeleteView):
    """Удаление курса, доступное только администратору."""

    model = Course
    template_name = 'courses/confirm_delete.html'
    success_url = reverse_lazy('courses:index')

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        context['title'] = 'Удаление курса'
        context['warning'] = (
            f'Курс «{self.object}» и все его лекции будут удалены безвозвратно.'
        )
        context['cancel_url'] = reverse('courses:detail', args=[self.object.pk])
        return context

    def form_valid(self, form) -> HttpResponse:
        messages.success(self.request, 'Курс удалён.')
        return super().form_valid(form)


class CourseEnrollView(LoginRequiredMixin, View):
    """Записывает студента на курс.

    Действие доступно только методом POST и только пользователю с ролью
    студента: право проверяется сервисом, а не скрытой кнопкой.
    """

    def post(self, request, *args, **kwargs) -> HttpResponse:
        """Создаёт запись на курс и возвращает на страницу курса."""
        course = get_object_or_404(Course, pk=kwargs['pk'])
        enroll_student(request.user, course)
        messages.success(request, 'Вы записаны на курс.')
        return redirect(course.get_absolute_url())


class CourseUnenrollView(LoginRequiredMixin, View):
    """Отписывает студента от курса."""

    def post(self, request, *args, **kwargs) -> HttpResponse:
        """Удаляет запись на курс и возвращает на страницу курса."""
        course = get_object_or_404(Course, pk=kwargs['pk'])
        unenroll_student(request.user, course)
        messages.success(request, 'Вы отписаны от курса.')
        return redirect(course.get_absolute_url())


class LectureCreateView(LectureManagementMixin, CreateView):
    """Добавление лекции к курсу."""

    model = Lecture
    form_class = LectureForm
    template_name = 'courses/lecture_form.html'

    def get_course(self) -> Course:
        return get_object_or_404(Course, pk=self.kwargs['course_pk'])

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        context['course'] = self._resolve_course()
        context['title'] = 'Новая лекция'
        context['cancel_url'] = self._resolve_course().get_absolute_url()
        return context

    def form_valid(self, form) -> HttpResponse:
        create_lecture(
            self.request.user,
            self._resolve_course(),
            title=form.cleaned_data['title'],
            content=form.cleaned_data['content'],
            order=form.cleaned_data['order'],
            document=form.files.get('document'),
        )
        messages.success(self.request, 'Лекция добавлена.')
        return redirect(self.get_success_url())


class LectureUpdateView(LectureManagementMixin, UpdateView):
    """Редактирование лекции."""

    model = Lecture
    form_class = LectureForm
    template_name = 'courses/lecture_form.html'

    def get_course(self) -> Course:
        return self.get_object().course

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        context['course'] = self._resolve_course()
        context['title'] = 'Редактирование лекции'
        context['cancel_url'] = self._resolve_course().get_absolute_url()
        return context

    def form_valid(self, form) -> HttpResponse:
        """Обновляет лекцию, различая замену и удаление документа.

        `form.cleaned_data['document']` не годится как признак замены: если
        новый файл не выбран, Django возвращает в нём прежний `FieldFile`
        («оставить как есть»). Поэтому новый файл берётся напрямую из
        `form.files`, а очистка распознаётся по `False` из снятого чекбокса.
        """
        update_lecture(
            self.request.user,
            self.object,
            title=form.cleaned_data['title'],
            content=form.cleaned_data['content'],
            order=form.cleaned_data['order'],
            document=form.files.get('document'),
            remove_document=form.cleaned_data['document'] is False,
        )
        messages.success(self.request, 'Лекция обновлена.')
        return redirect(self.get_success_url())


class LectureDeleteView(LectureManagementMixin, DeleteView):
    """Удаление лекции."""

    model = Lecture
    template_name = 'courses/confirm_delete.html'

    def get_course(self) -> Course:
        return self.get_object().course

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        context['title'] = 'Удаление лекции'
        context['warning'] = f'Лекция «{self.object.title}» будет удалена безвозвратно.'
        context['cancel_url'] = self.get_success_url()
        return context

    def form_valid(self, form) -> HttpResponse:
        delete_lecture(self.request.user, self.object)
        messages.success(self.request, 'Лекция удалена.')
        return redirect(self.get_success_url())


class LectureDocumentDownloadView(LoginRequiredMixin, View):
    """Отдаёт документ лекции авторизованному пользователю.

    Файлы лежат в `MEDIA_ROOT` и не раздаются напрямую: скачивание идёт через
    эту вьюху, которая проверяет право на просмотр курса, отдаёт файл как
    вложение и не раскрывает путь на диске.
    """

    def get(self, request, *args, **kwargs) -> FileResponse:
        """Возвращает документ лекции в виде скачиваемого файла."""
        lecture = get_object_or_404(
            Lecture.objects.select_related('course'),
            pk=kwargs['pk'],
        )
        if not can_view_course(request.user, lecture.course):
            raise PermissionDenied('Недостаточно прав для скачивания документа.')
        if not lecture.document:
            raise Http404('У лекции нет документа.')
        return FileResponse(
            lecture.document.open('rb'),
            as_attachment=True,
            filename=Path(lecture.document.name).name,
        )


class LectureContentGenerateView(LoginRequiredMixin, View):
    """Формирует содержание лекции по документу через live-модель.

    Отвечает JSON: текст конспекта при успехе или безопасное сообщение об
    ошибке. Документ только читается — генерация не создаёт и не изменяет
    лекцию, а ключ модели остаётся на сервере и в ответы не попадает.
    """

    def post(self, request, *args, **kwargs) -> JsonResponse:
        """Возвращает сгенерированное содержание лекции."""
        course_pk = request.POST.get('course_pk', '')
        if not course_pk.isdigit():
            return self._error('Не указан курс.', 400)
        course = get_object_or_404(Course, pk=int(course_pk))
        if not can_manage_lectures(request.user, course):
            raise PermissionDenied('Недостаточно прав для генерации содержания.')
        lecture = self._resolve_lecture(request, course)
        try:
            content = self._generate(request, lecture)
        except ValidationError as error:
            return self._error(' '.join(error.messages), 400)
        except ai.AiUnsupportedDocumentError as error:
            return self._error(str(error), 400)
        except ai.AiNotConfiguredError:
            logger.warning('Генерация запрошена без настроек подключения к модели.')
            return self._error(ai.AI_NOT_CONFIGURED_ERROR, 503)
        except ai.AiGenerationError:
            logger.exception('Модель не смогла сформировать содержание лекции.')
            return self._error(ai.AI_UNAVAILABLE_ERROR, 502)
        return JsonResponse({'content': content})

    def _resolve_lecture(self, request, course: Course) -> Lecture | None:
        """Находит лекцию формы, если она передана, и проверяет её курс."""
        lecture_pk = request.POST.get('lecture_pk', '')
        if not lecture_pk:
            return None
        if not lecture_pk.isdigit():
            raise Http404('Лекция не найдена.')
        return get_object_or_404(Lecture, pk=int(lecture_pk), course=course)

    def _generate(self, request, lecture: Lecture | None) -> str:
        """Берёт документ из запроса или у лекции и запрашивает текст у модели."""
        document = request.FILES.get('document')
        if document is not None:
            validate_lecture_document(document)
            return ai.generate_lecture_content(document, document.name)
        if lecture is not None and lecture.document:
            stored_document = lecture.document.open('rb')
            try:
                return ai.generate_lecture_content(
                    stored_document,
                    lecture.document.name,
                )
            finally:
                stored_document.close()
        raise ValidationError('Сначала загрузите документ лекции.')

    @staticmethod
    def _error(message: str, status: int) -> JsonResponse:
        """Возвращает безопасное сообщение об ошибке в формате JSON."""
        return JsonResponse({'error': message}, status=status)


class QuizManagementMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Допускает к управлению работами администратора и преподавателя курса.

    `raise_exception` намеренно не включён: анонимный пользователь должен
    получить перенаправление на вход (302), а вошедший без прав — 403.
    """

    def test_func(self) -> bool:
        """Проверяет право пользователя вести работы курса."""
        return can_manage_lectures(self.request.user, self._resolve_quiz_course())

    def get_course(self) -> Course:
        """Возвращает курс, к которому относится выполняемое действие."""
        raise NotImplementedError

    def get_success_url(self) -> str:
        """Возвращает страницу курса после успешного действия."""
        return reverse('courses:detail', args=[self._resolve_quiz_course().pk])

    def _resolve_quiz_course(self) -> Course:
        """Кэширует курс: он не теряется после удаления работы."""
        if not hasattr(self, '_quiz_course'):
            self._quiz_course = self.get_course()
        return self._quiz_course


class QuizCreateView(QuizManagementMixin, CreateView):
    """Создание контрольной работы курса."""

    model = Quiz
    form_class = QuizForm
    template_name = 'courses/quiz_form.html'

    def get_course(self) -> Course:
        return get_object_or_404(Course, pk=self.kwargs['course_pk'])

    def get_form_kwargs(self) -> dict:
        kwargs = super().get_form_kwargs()
        kwargs['course'] = self._resolve_quiz_course()
        return kwargs

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        context['course'] = self._resolve_quiz_course()
        context['title'] = 'Новая контрольная работа'
        context['cancel_url'] = self._resolve_quiz_course().get_absolute_url()
        return context

    def form_valid(self, form) -> HttpResponse:
        create_quiz(
            self.request.user,
            self._resolve_quiz_course(),
            title=form.cleaned_data['title'],
            question_count=form.cleaned_data['question_count'],
            lectures=form.cleaned_data['lectures'],
        )
        messages.success(self.request, 'Контрольная работа создана.')
        return redirect(self.get_success_url())


class QuizDetailView(LoginRequiredMixin, DetailView):
    """Страница контрольной работы.

    Преподавателю показываются варианты с правильными ответами, студенту —
    только количество вопросов, состояние попытки и возможность её пройти.
    """

    model = Quiz
    template_name = 'courses/quiz_detail.html'
    context_object_name = 'quiz'

    def get_queryset(self):
        """Подгружает курс, лекции и варианты работы."""
        return Quiz.objects.select_related('course').prefetch_related(
            'lectures',
            'variants',
        )

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        quiz = self.object
        can_manage = can_manage_lectures(self.request.user, quiz.course)
        attempt = QuizAttempt.objects.filter(
            quiz=quiz,
            student=self.request.user,
        ).first()
        context['can_manage_lectures'] = can_manage
        context['students_count'] = quiz.course.students.count()
        context['variants_count'] = quiz.variants.count()
        context['variants'] = list(quiz.variants.all()) if can_manage else []
        context['attempt'] = attempt
        context['can_take'] = (
            is_enrolled(self.request.user, quiz.course) and attempt is None
        )
        if can_manage:
            context['attempts'] = quiz.attempts.select_related('student')
        return context


class QuizGenerateView(LoginRequiredMixin, View):
    """Генерирует варианты работы через live-модель."""

    def post(self, request, *args, **kwargs) -> HttpResponse:
        """Создаёт варианты и возвращает на страницу работы."""
        quiz = get_object_or_404(
            Quiz.objects.select_related('course'),
            pk=kwargs['pk'],
        )
        if not can_manage_lectures(request.user, quiz.course):
            raise PermissionDenied('Недостаточно прав для генерации работы.')
        try:
            count = generate_quiz_variants(request.user, quiz)
        except (QuizGenerationError, ai.AiUnsupportedDocumentError) as error:
            messages.error(request, str(error))
        except ai.AiNotConfiguredError:
            messages.error(request, ai.AI_NOT_CONFIGURED_ERROR)
        except ai.AiGenerationError:
            logger.exception('Модель не смогла сгенерировать работу.')
            messages.error(request, ai.AI_UNAVAILABLE_ERROR)
        else:
            messages.success(request, f'Сгенерировано вариантов: {count}.')
        return redirect(quiz.get_absolute_url())


class QuizDeleteView(QuizManagementMixin, DeleteView):
    """Удаление контрольной работы."""

    model = Quiz
    template_name = 'courses/confirm_delete.html'

    def get_course(self) -> Course:
        return self.get_object().course

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        context['title'] = 'Удаление контрольной работы'
        context['warning'] = (
            f'Работа «{self.object.title}» вместе с вариантами и попытками '
            'будет удалена безвозвратно.'
        )
        context['cancel_url'] = self.object.get_absolute_url()
        return context

    def form_valid(self, form) -> HttpResponse:
        delete_quiz(self.request.user, self.object)
        messages.success(self.request, 'Контрольная работа удалена.')
        return redirect(self.get_success_url())


class QuizTakeView(LoginRequiredMixin, View):
    """Прохождение контрольной работы студентом.

    Студенту отдаются только тексты вопросов и варианты ответов: правильные
    ответы остаются на сервере до отправки формы.
    """

    template_name = 'courses/quiz_take.html'

    def get(self, request, *args, **kwargs) -> HttpResponse:
        """Показывает вопросы варианта без правильных ответов."""
        quiz = self._resolve_quiz(request)
        attempt = QuizAttempt.objects.filter(
            quiz=quiz,
            student=request.user,
        ).first()
        if attempt is not None:
            return redirect(reverse('courses:quiz_result', args=[attempt.pk]))
        variant = pick_quiz_variant(quiz)
        if variant is None:
            messages.error(request, 'Варианты работы ещё не сгенерированы.')
            return redirect(quiz.get_absolute_url())
        return self._render(request, quiz, variant)

    def post(self, request, *args, **kwargs) -> HttpResponse:
        """Проверяет ответы и сохраняет единственную попытку студента."""
        quiz = self._resolve_quiz(request)
        variant = pick_quiz_variant(quiz)
        if variant is None:
            messages.error(request, 'Варианты работы ещё не сгенерированы.')
            return redirect(quiz.get_absolute_url())
        answers = self._collect_answers(request, len(variant.questions))
        if answers is None:
            return self._render(
                request,
                quiz,
                variant,
                error='Ответьте на все вопросы работы.',
            )
        attempt = take_quiz(request.user, quiz, answers)
        return redirect(reverse('courses:quiz_result', args=[attempt.pk]))

    def _resolve_quiz(self, request) -> Quiz:
        """Возвращает работу, доступную записанному студенту."""
        quiz = get_object_or_404(
            Quiz.objects.select_related('course'),
            pk=self.kwargs['pk'],
        )
        if not is_enrolled(request.user, quiz.course):
            raise PermissionDenied('Пройти работу может только записанный студент.')
        return quiz

    def _collect_answers(self, request, question_count: int) -> list[int] | None:
        """Читает ответы формы; `None`, если отвечены не все вопросы."""
        answers: list[int] = []
        for index in range(question_count):
            value = request.POST.get(f'question-{index}', '')
            if not value.isdigit():
                return None
            answers.append(int(value))
        return answers

    def _render(
        self,
        request,
        quiz: Quiz,
        variant: QuizVariant,
        error: str = '',
    ) -> HttpResponse:
        """Показывает вопросы варианта, не раскрывая правильные ответы."""
        questions = [
            {
                'number': number,
                'text': question['text'],
                'options': question['options'],
            }
            for number, question in enumerate(variant.questions, start=1)
        ]
        return render(
            request,
            self.template_name,
            {'quiz': quiz, 'questions': questions, 'error': error},
        )


class QuizResultView(LoginRequiredMixin, DetailView):
    """Результат прохождения работы.

    Студент видит только свою попытку, преподаватель — попытки своих курсов,
    администратор — любую. Чужая попытка отдаёт 404, чтобы не раскрывать её
    существование.
    """

    model = QuizAttempt
    template_name = 'courses/quiz_result.html'
    context_object_name = 'attempt'

    def get_queryset(self):
        """Ограничивает доступные попытки ролью пользователя."""
        queryset = QuizAttempt.objects.select_related(
            'quiz',
            'quiz__course',
            'student',
            'variant',
        )
        user = self.request.user
        if can_manage_course(user):
            return queryset
        return queryset.filter(Q(student=user) | Q(quiz__course__teacher=user))

    def get_context_data(self, **kwargs) -> dict:
        context = super().get_context_data(**kwargs)
        attempt = self.object
        answers = attempt.answers
        rows = []
        for number, question in enumerate(attempt.variant.questions, start=1):
            chosen = answers[number - 1] if number - 1 < len(answers) else None
            options = question['options']
            rows.append(
                {
                    'number': number,
                    'text': question['text'],
                    'chosen_text': (
                        options[chosen]
                        if chosen is not None and chosen < len(options)
                        else None
                    ),
                    'correct_text': options[question['correct']],
                    'is_correct': chosen == question['correct'],
                }
            )
        context['rows'] = rows
        return context

