"""Формы приложения courses: курсы и лекции."""

from django import forms

from accounts.models import User

from .models import (
    LECTURE_DOCUMENT_EXTENSIONS,
    QUIZ_MAX_QUESTION_COUNT,
    Course,
    Lecture,
    Quiz,
)

_FORM_CONTROL_CLASS = 'form-control'
_FORM_SELECT_CLASS = 'form-select'
_TEACHER_ROLE_ERROR = (
    'Преподавателем курса может быть только пользователь '
    'с ролью «Преподаватель».'
)
_LECTURE_DOCUMENT_HELP_TEXT = (
    'Добавить pdf, md или другой текстовый файл с подробной информацией '
    'о данной лекции'
)


class _LectureDocumentInput(forms.ClearableFileInput):
    """Виджет документа лекции с русскими подписями.

    Django хранит эти подписи атрибутами класса, а в проекте `LANGUAGE_CODE`
    английский, поэтому переводим их здесь.
    """

    clear_checkbox_label = 'Удалить документ'
    initial_text = 'Текущий документ:'
    input_text = 'Заменить документ:'


class CourseForm(forms.ModelForm):
    """Форма создания и редактирования курса."""

    class Meta:
        model = Course
        fields = ('title', 'description', 'teacher')
        labels = {
            'title': 'Название',
            'description': 'Описание',
            'teacher': 'Преподаватель',
        }
        widgets = {'description': forms.Textarea(attrs={'rows': 5})}

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.fields['teacher'].queryset = User.objects.filter(
            role=User.Role.TEACHER,
            is_active=True,
        ).order_by('username')
        self.fields['teacher'].empty_label = 'Не назначен'
        for name, field in self.fields.items():
            widget_class = (
                _FORM_SELECT_CLASS if name == 'teacher' else _FORM_CONTROL_CLASS
            )
            field.widget.attrs['class'] = widget_class

    def clean_teacher(self):
        """Разрешает закреплять за курсом только преподавателей."""
        teacher = self.cleaned_data.get('teacher')
        if teacher is not None and teacher.role != User.Role.TEACHER:
            raise forms.ValidationError(_TEACHER_ROLE_ERROR)
        return teacher


class LectureForm(forms.ModelForm):
    """Форма создания и редактирования лекции."""

    class Meta:
        model = Lecture
        fields = ('title', 'document', 'content', 'order')
        labels = {
            'title': 'Тема',
            'content': 'Содержание',
            'order': 'Порядок',
            'document': 'Добавить документ',
        }
        help_texts = {'document': _LECTURE_DOCUMENT_HELP_TEXT}
        widgets = {
            'content': forms.Textarea(attrs={'rows': 8}),
            'document': _LectureDocumentInput(
                attrs={'accept': ', '.join(LECTURE_DOCUMENT_EXTENSIONS)}
            ),
        }

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = _FORM_CONTROL_CLASS


class QuizForm(forms.ModelForm):
    """Форма создания контрольной работы.

    Список лекций ограничен лекциями курса, который передаёт вьюха: работа
    курса не может опираться на чужие лекции.
    """

    class Meta:
        model = Quiz
        fields = ('title', 'question_count', 'lectures')
        labels = {
            'title': 'Название',
            'question_count': 'Количество вопросов',
            'lectures': 'Лекции, на которые опирается работа',
        }
        widgets = {
            'question_count': forms.NumberInput(
                attrs={'min': 1, 'max': QUIZ_MAX_QUESTION_COUNT}
            ),
            'lectures': forms.CheckboxSelectMultiple(),
        }

    def __init__(self, *args, course: Course | None = None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.course = course
        if course is None:
            self.fields['lectures'].queryset = Lecture.objects.none()
        else:
            self.fields['lectures'].queryset = course.lectures.all()
        self.fields['title'].widget.attrs['class'] = _FORM_CONTROL_CLASS
        self.fields['question_count'].widget.attrs['class'] = _FORM_CONTROL_CLASS
        self.fields['lectures'].widget.attrs['class'] = 'form-check-input'

    def clean_lectures(self):
        """Требует выбрать хотя бы одну лекцию именно этого курса."""
        lectures = self.cleaned_data['lectures']
        if not lectures:
            raise forms.ValidationError('Выберите хотя бы одну лекцию.')
        if self.course is not None and any(
            lecture.course_id != self.course.pk for lecture in lectures
        ):
            raise forms.ValidationError(
                'Все лекции должны принадлежать этому курсу.'
            )
        return lectures
