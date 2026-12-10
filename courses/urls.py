"""Маршруты приложения courses."""

from django.urls import path

from .views import (
    CourseCreateView,
    CourseDeleteView,
    CourseDetailView,
    CourseEnrollView,
    CourseIndexView,
    CourseUnenrollView,
    CourseUpdateView,
    LectureContentGenerateView,
    LectureCreateView,
    LectureDeleteView,
    LectureDocumentDownloadView,
    LectureUpdateView,
    QuizCreateView,
    QuizDeleteView,
    QuizDetailView,
    QuizGenerateView,
    QuizResultView,
    QuizTakeView,
)

app_name = 'courses'

urlpatterns = [
    path('', CourseIndexView.as_view(), name='index'),
    path('create/', CourseCreateView.as_view(), name='create'),
    path('<int:pk>/', CourseDetailView.as_view(), name='detail'),
    path('<int:pk>/update/', CourseUpdateView.as_view(), name='update'),
    path('<int:pk>/delete/', CourseDeleteView.as_view(), name='delete'),
    path('<int:pk>/enroll/', CourseEnrollView.as_view(), name='enroll'),
    path('<int:pk>/unenroll/', CourseUnenrollView.as_view(), name='unenroll'),
    path(
        '<int:course_pk>/lectures/create/',
        LectureCreateView.as_view(),
        name='lecture_create',
    ),
    path(
        'lectures/<int:pk>/update/',
        LectureUpdateView.as_view(),
        name='lecture_update',
    ),
    path(
        'lectures/<int:pk>/delete/',
        LectureDeleteView.as_view(),
        name='lecture_delete',
    ),
    path(
        'lectures/<int:pk>/document/',
        LectureDocumentDownloadView.as_view(),
        name='lecture_document_download',
    ),
    path(
        'lectures/generate-content/',
        LectureContentGenerateView.as_view(),
        name='lecture_generate_content',
    ),
    path(
        '<int:course_pk>/quizzes/create/',
        QuizCreateView.as_view(),
        name='quiz_create',
    ),
    path('quizzes/<int:pk>/', QuizDetailView.as_view(), name='quiz_detail'),
    path(
        'quizzes/<int:pk>/generate/',
        QuizGenerateView.as_view(),
        name='quiz_generate',
    ),
    path('quizzes/<int:pk>/delete/', QuizDeleteView.as_view(), name='quiz_delete'),
    path('quizzes/<int:pk>/take/', QuizTakeView.as_view(), name='quiz_take'),
    path(
        'quizzes/attempts/<int:pk>/',
        QuizResultView.as_view(),
        name='quiz_result',
    ),
]
