"""Django Jazzmin UserAdmin with inline per-topic checkboxes, progress %, and quick actions."""

from __future__ import annotations

import json

from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import ReadOnlyPasswordHashField
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join

from accounts.models import User, is_valid_phone, normalize_phone
from courses.models import Topic


class AdminUserCreationForm(forms.ModelForm):
    """Form for creating a User in Django admin."""

    password = forms.CharField(label='Пароль', widget=forms.PasswordInput)
    allowed_topics = forms.ModelMultipleChoiceField(
        queryset=Topic.objects.order_by('number'),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label='Открытые темы',
    )

    class Meta:
        model = User
        fields = (
            'phone',
            'first_name',
            'last_name',
            'preferred_language',
            'has_full_access',
            'allowed_topics',
        )

    def clean_phone(self):
        normalized = normalize_phone(self.cleaned_data['phone'])
        if not is_valid_phone(normalized):
            raise forms.ValidationError('Введите корректный номер телефона (7–15 цифр).')
        if User.objects.filter(phone=normalized).exists():
            raise forms.ValidationError('Пользователь с таким номером уже существует.')
        return normalized

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data['password'])
        if commit:
            user.save()
            self.save_m2m()
        return user


class AdminUserChangeForm(forms.ModelForm):
    """Form for editing a User in Django admin."""

    password = ReadOnlyPasswordHashField(
        label='Пароль',
        help_text='Пароли хранятся в зашифрованном виде. Вы можете сбросить пароль стандартной формой.',
    )
    allowed_topics = forms.ModelMultipleChoiceField(
        queryset=Topic.objects.order_by('number'),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label='Открытые темы',
    )

    class Meta:
        model = User
        fields = '__all__'


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Jazzmin-styled User administration with per-topic checkboxes and instant AJAX save."""

    form = AdminUserChangeForm
    add_form = AdminUserCreationForm

    list_display = (
        'phone',
        'full_name_display',
        'topic_access_controls',
        'progress_display',
        'preferred_language',
        'is_active',
        'date_joined',
    )
    list_filter = ('has_full_access', 'allowed_topics', 'preferred_language', 'is_active', 'is_staff')
    search_fields = ('phone', 'first_name', 'last_name')
    ordering = ('-date_joined',)
    readonly_fields = ('date_joined', 'last_login')

    fieldsets = (
        ('Учётная запись', {'fields': ('phone', 'password')}),
        ('Профиль студента', {'fields': ('first_name', 'last_name', 'avatar', 'preferred_language')}),
        (
            'Доступ к курсу (галочки по темам)',
            {
                'fields': ('has_full_access', 'allowed_topics'),
                'description': 'Отметьте «Полный доступ» или поставьте галочки рядом с нужными темами.',
            },
        ),
        (
            'Права и даты',
            {
                'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions', 'last_login', 'date_joined'),
            },
        ),
    )

    add_fieldsets = (
        (
            'Новый пользователь',
            {
                'classes': ('wide',),
                'fields': (
                    'phone',
                    'first_name',
                    'last_name',
                    'password',
                    'preferred_language',
                    'has_full_access',
                    'allowed_topics',
                ),
            },
        ),
    )

    actions = (
        'grant_full_access',
        'revoke_access',
    )

    class Media:
        js = ('admin/js/topic_access.js',)

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('allowed_topics')

    def changelist_view(self, request, extra_context=None):
        self._cached_topics = list(Topic.objects.order_by('number'))
        return super().changelist_view(request, extra_context=extra_context)

    def get_urls(self):
        custom_urls = [
            path(
                '<int:user_id>/toggle-access/',
                self.admin_site.admin_view(self.toggle_access_view),
                name='accounts_user_toggle_access',
            ),
        ]
        return custom_urls + super().get_urls()

    def toggle_access_view(self, request, user_id: int):
        """Handle instant AJAX checkbox toggle for full access or individual topics."""
        if request.method != 'POST':
            return JsonResponse({'ok': False, 'error': 'Method not allowed'}, status=405)

        user = get_object_or_404(User, pk=user_id)
        if not self.has_change_permission(request, user):
            return JsonResponse({'ok': False, 'error': 'Permission denied'}, status=403)

        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse({'ok': False, 'error': 'Invalid JSON'}, status=400)

        mode = payload.get('mode')
        enabled = bool(payload.get('enabled'))

        if mode == 'full':
            user.has_full_access = enabled
            user.access_from_topic = None
            user.access_to_topic = None
            user.save(update_fields=['has_full_access', 'access_from_topic', 'access_to_topic'])
        elif mode == 'topic':
            topic_id = payload.get('topic_id')
            topic = get_object_or_404(Topic, pk=topic_id)
            if user.has_full_access:
                user.has_full_access = False
            user.access_from_topic = None
            user.access_to_topic = None
            user.save(update_fields=['has_full_access', 'access_from_topic', 'access_to_topic'])
            if enabled:
                user.allowed_topics.add(topic)
            else:
                user.allowed_topics.remove(topic)
        else:
            return JsonResponse({'ok': False, 'error': 'Unknown mode'}, status=400)

        return JsonResponse({
            'ok': True,
            'has_full_access': user.has_full_access,
            'allowed_topic_ids': list(user.allowed_topics.values_list('id', flat=True)),
        })

    @admin.display(description='ФИО')
    def full_name_display(self, obj: User) -> str:
        return obj.get_full_name()

    @admin.display(description='Доступ к темам')
    def topic_access_controls(self, obj: User) -> str:
        topics = getattr(self, '_cached_topics', None)
        if topics is None:
            topics = list(Topic.objects.order_by('number'))

        toggle_url = reverse('admin:accounts_user_toggle_access', args=[obj.pk])
        allowed_ids = {t.id for t in obj.allowed_topics.all()}
        full_checked = 'checked' if obj.has_full_access else ''

        topic_items = format_html_join(
            '',
            '<label class="topic-access-item" title="{}">'
            '<input type="checkbox" class="topic-access-checkbox" data-mode="topic" data-topic-id="{}" data-toggle-url="{}" {} {}>'
            '<span>Тема №{}: {}</span>'
            '</label>',
            (
                (
                    f'Тема №{t.number}: {t.title_ru}',
                    t.id,
                    toggle_url,
                    'checked' if (obj.has_full_access or t.id in allowed_ids or obj.has_admin_access_to_topic(t.number)) else '',
                    'disabled' if obj.has_full_access else '',
                    t.number,
                    t.title_ru,
                )
                for t in topics
            ),
        )

        empty_msg = format_html('<span class="text-muted small">Темы ещё не добавлены</span>') if not topics else ''

        return format_html(
            '<div class="topic-access-wrap" data-user-id="{}">'
            '<label class="topic-access-full">'
            '<input type="checkbox" class="topic-access-checkbox" data-mode="full" data-toggle-url="{}" {}>'
            '<span>Полный доступ</span>'
            '</label>'
            '<div class="topic-access-list">{}{}</div>'
            '<span class="topic-access-status" aria-live="polite"></span>'
            '</div>',
            obj.pk,
            toggle_url,
            full_checked,
            topic_items,
            empty_msg,
        )

    @admin.display(description='Прогресс')
    def progress_display(self, obj: User) -> str:
        from courses.services import get_course_progress

        progress = get_course_progress(obj)
        pct = progress['percent']
        completed = progress['completed_topics']
        total = progress['total_topics']
        return format_html(
            '<span class="font-weight-bold text-primary">{}%</span> <small class="text-muted">({}/{})</small>',
            pct,
            completed,
            total,
        )

    @admin.action(description='Выдать полный доступ ко всем темам')
    def grant_full_access(self, request, queryset):
        updated = queryset.update(has_full_access=True, access_from_topic=None, access_to_topic=None)
        self.message_user(request, f'Полный доступ выдан пользователям: {updated}.', messages.SUCCESS)

    @admin.action(description='Закрыть весь доступ к темам')
    def revoke_access(self, request, queryset):
        for user in queryset:
            user.allowed_topics.clear()
        updated = queryset.update(has_full_access=False, access_from_topic=None, access_to_topic=None)
        self.message_user(request, f'Доступ закрыт пользователям: {updated}.', messages.WARNING)
