"""Staff-only Django Jazzmin views for student progress and mistake monitoring."""

from __future__ import annotations

from django.contrib import admin
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404, render

from courses.analytics import build_monitoring_dashboard_data, build_student_monitoring_data

User = get_user_model()


@admin.site.admin_view
def monitoring_dashboard_view(request):
    """Render the Jazzmin Monitoring & Analytics Dashboard."""
    raw_topic = (request.GET.get('topic') or '').strip()
    topic_number = None
    if raw_topic:
        try:
            topic_number = int(raw_topic)
        except ValueError:
            topic_number = None

    include_staff = request.GET.get('include_staff') == '1'
    analytics_data = build_monitoring_dashboard_data(
        topic_number=topic_number,
        include_staff=include_staff,
    )

    context = {
        **admin.site.each_context(request),
        'title': 'Мониторинг и аналитика обучения',
        **analytics_data,
    }
    return render(request, 'admin/courses/monitoring_dashboard.html', context)


@admin.site.admin_view
def monitoring_student_detail_view(request, user_id: int):
    """Render detailed topic progress and exact mistake log for a single student."""
    student = get_object_or_404(User, pk=user_id)
    student_data = build_student_monitoring_data(student)

    context = {
        **admin.site.each_context(request),
        'title': f'Мониторинг: {student.get_full_name()}',
        **student_data,
    }
    return render(request, 'admin/courses/monitoring_student_detail.html', context)
