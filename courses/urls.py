"""URL configuration for courses app."""

from django.urls import path

from courses import views

app_name = 'courses'

urlpatterns = [
    path('', views.dashboard_view, name='dashboard'),
    path('topics/<int:topic_number>/', views.topic_detail_view, name='topic_detail'),
    path(
        'topics/<int:topic_number>/stages/<int:stage_number>/',
        views.stage_detail_view,
        name='stage_detail',
    ),
    path(
        'topics/<int:topic_number>/homework/',
        views.homework_detail_view,
        name='homework_detail',
    ),
    path(
        'api/stage-tasks/<int:task_id>/submit/',
        views.submit_stage_task_view,
        name='submit_stage_task',
    ),
    path(
        'api/homework-tasks/<int:task_id>/submit/',
        views.submit_homework_task_view,
        name='submit_homework_task',
    ),
]
