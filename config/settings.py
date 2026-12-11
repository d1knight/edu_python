"""Django settings for the Python Basic interactive learning platform."""

import os
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')

SECRET_KEY = os.getenv(
    'DJANGO_SECRET_KEY',
    'django-insecure-python-basic-dev-key-change-in-production-7c9f2a',
)

DEBUG = os.getenv('DJANGO_DEBUG', 'True').strip().lower() in ('1', 'true', 'yes', 'on')

ALLOWED_HOSTS = [
    h.strip()
    for h in os.getenv('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1,testserver').split(',')
    if h.strip()
]

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv('DJANGO_CSRF_TRUSTED_ORIGINS', '').split(',')
    if origin.strip()
]

USE_X_FORWARDED_HOST = True
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
USE_HTTPS = os.getenv('DJANGO_USE_HTTPS', 'False').strip().lower() in ('1', 'true', 'yes', 'on')
if USE_HTTPS:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True

INSTALLED_APPS = [
    'jazzmin',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'core',
    'accounts',
    'courses',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'core.middleware.LanguageMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'core.context_processors.i18n_context',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


def _build_database_config():
    database_url = os.getenv('DATABASE_URL', '').strip()
    if database_url.startswith(('postgres://', 'postgresql://')):
        parsed = urlparse(database_url)
        return {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': parsed.path.lstrip('/'),
            'USER': parsed.username or '',
            'PASSWORD': parsed.password or '',
            'HOST': parsed.hostname or '127.0.0.1',
            'PORT': str(parsed.port or 5432),
            'CONN_MAX_AGE': 60,
        }

    if os.getenv('DB_ENGINE', '').strip().lower() == 'postgresql':
        return {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.getenv('POSTGRES_DB', 'python_basic'),
            'USER': os.getenv('POSTGRES_USER', 'postgres'),
            'PASSWORD': os.getenv('POSTGRES_PASSWORD', ''),
            'HOST': os.getenv('POSTGRES_HOST', '127.0.0.1'),
            'PORT': os.getenv('POSTGRES_PORT', '5432'),
            'CONN_MAX_AGE': 60,
        }

    return {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
        'OPTIONS': {
            'timeout': 20,
        },
    }


DATABASES = {
    'default': _build_database_config(),
}

AUTH_USER_MODEL = 'accounts.User'
LOGIN_URL = 'accounts:login'
LOGIN_REDIRECT_URL = 'courses:dashboard'
LOGOUT_REDIRECT_URL = 'accounts:login'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 6}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'ru'
TIME_ZONE = 'Asia/Tashkent'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'

if not DEBUG:
    STORAGES = {
        'default': {
            'BACKEND': 'django.core.files.storage.FileSystemStorage',
        },
        'staticfiles': {
            'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage',
        },
    }

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Django Jazzmin configuration
JAZZMIN_SETTINGS = {
    'site_title': 'Python Basic Admin',
    'site_header': 'Python Basic',
    'site_brand': 'Python Basic LMS',
    'site_icon': 'img/python-logo.png',
    'site_logo': 'img/python-logo.png',
    'site_logo_classes': '',
    'welcome_sign': 'Панель управления курсом Python Basic',
    'copyright': 'Python Basic EdTech Platform',
    'search_model': ['accounts.User', 'courses.Topic'],
    'user_avatar': 'avatar',
    'topmenu_links': [
        {'name': 'Открыть сайт', 'url': 'courses:dashboard', 'new_window': False},
        {'name': 'Мониторинг', 'url': 'admin_monitoring'},
        {'name': 'Заявки на доступ', 'url': 'admin:accounts_accessrequest_changelist'},
        {'name': 'Темы курса', 'url': 'admin:courses_topic_changelist'},
        {'name': 'Студенты', 'url': 'admin:accounts_user_changelist'},
    ],
    'custom_links': {
        'courses': [
            {
                'name': 'Мониторинг и аналитика',
                'url': 'admin_monitoring',
                'icon': 'fas fa-chart-bar',
            },
        ],
    },
    'show_sidebar': True,
    'navigation_expanded': True,
    'hide_apps': [],
    'hide_models': [],
    'order_with_respect_to': [
        'accounts',
        'accounts.User',
        'accounts.AccessRequest',
        'courses',
        'courses.Topic',
        'courses.Stage',
        'courses.StageTask',
        'courses.HomeworkTask',
        'courses.UserStageTaskProgress',
        'courses.UserHomeworkTaskProgress',
    ],
    'icons': {
        'auth': 'fas fa-users-cog',
        'auth.Group': 'fas fa-users',
        'accounts': 'fas fa-user-shield',
        'accounts.User': 'fas fa-user-graduate',
        'accounts.AccessRequest': 'fas fa-inbox',
        'courses': 'fas fa-graduation-cap',
        'courses.Topic': 'fas fa-book-open',
        'courses.Stage': 'fas fa-layer-group',
        'courses.StageTask': 'fas fa-tasks',
        'courses.HomeworkTask': 'fas fa-clipboard-check',
        'courses.UserStageTaskProgress': 'fas fa-chart-line',
        'courses.UserHomeworkTaskProgress': 'fas fa-award',
    },
    'default_icon_parents': 'fas fa-folder',
    'default_icon_children': 'fas fa-circle',
    'related_modal_active': False,
    'custom_css': 'admin/css/custom_jazzmin.css',
    'custom_js': 'admin/js/admin_notifications.js',
    'use_google_fonts_cdn': True,
    'show_ui_builder': False,
    'changeform_format': 'single',
    'changeform_format_overrides': {
        'accounts.User': 'single',
        'courses.Topic': 'single',
        'courses.Stage': 'single',
    },
}

JAZZMIN_UI_TWEAKS = {
    'navbar_small_text': False,
    'footer_small_text': False,
    'body_small_text': False,
    'brand_small_text': False,
    'brand_colour': 'navbar-indigo',
    'accent': 'accent-indigo',
    'navbar': 'navbar-white navbar-light',
    'no_navbar_border': False,
    'navbar_fixed': True,
    'layout_boxed': False,
    'footer_fixed': False,
    'sidebar': 'sidebar-light-indigo',
    'sidebar_nav_small_text': False,
    'sidebar_disable_expand': False,
    'sidebar_nav_child_indent': True,
    'sidebar_nav_compact_style': False,
    'sidebar_nav_legacy_style': False,
    'sidebar_nav_flat_style': False,
    'theme': 'default',
    'dark_mode_theme': None,
    'button_classes': {
        'primary': 'btn-primary',
        'secondary': 'btn-outline-secondary',
        'info': 'btn-info',
        'warning': 'btn-warning',
        'danger': 'btn-danger',
        'success': 'btn-success',
    },
}
