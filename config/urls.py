"""URL configuration for Python Basic EdTech platform."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from core import views as core_views
from courses import admin_views as course_admin_views

urlpatterns = [
    path('admin/monitoring/', course_admin_views.monitoring_dashboard_view, name='admin_monitoring'),
    path(
        'admin/monitoring/student/<int:user_id>/',
        course_admin_views.monitoring_student_detail_view,
        name='admin_monitoring_student',
    ),
    path('admin/', admin.site.urls),
    path('set-language/', core_views.set_language, name='set_language'),
    path('accounts/', include('accounts.urls')),
    path('', include('courses.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
