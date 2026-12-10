"""Формы приложения courses: курсы и лекции."""

from django import forms

from accounts.models import User

from .models import LECTURE_DOCUMENT_EXTENSIONS, Course, Lecture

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
        fields = ('title', 'content', 'order', 'document')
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
