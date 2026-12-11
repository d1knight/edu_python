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
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from accounts.models import AccessRequest, User, is_valid_phone, normalize_phone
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
        self._catalog_emitted = False
        return super().changelist_view(request, extra_context=extra_context)

    @staticmethod
    def _summarize_user_access(user: User, topics: list[Topic]) -> tuple[str, str, list[int]]:
        """Return compact localized badge text, CSS variant class, and effective allowed topic IDs."""
        total = len(topics)
        explicit_ids = {t.id for t in user.allowed_topics.all()}
        if user.has_full_access:
            all_ids = [t.id for t in topics]
            return f'Полный доступ ({total}/{total})', 'is-full', all_ids

        allowed_topics = [
            t for t in topics
            if t.id in explicit_ids or user.has_admin_access_to_topic(t.number)
        ]
        allowed_ids = [t.id for t in allowed_topics]
        if not allowed_ids:
            return f'Нет доступа (0/{total})', 'is-none', []

        nums = sorted(t.number for t in allowed_topics)
        if len(nums) == 1:
            text = f'Тема №{nums[0]} (1/{total})'
        elif nums == list(range(nums[0], nums[-1] + 1)):
            text = f'Темы {nums[0]}–{nums[-1]} ({len(nums)}/{total})'
        elif len(nums) <= 5:
            text = f'Темы: {", ".join(map(str, nums))} ({len(nums)}/{total})'
        else:
            text = f'Открыто тем: {len(nums)}/{total}'
        return text, 'is-partial', allowed_ids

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
            granted = enabled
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
            granted = enabled
        elif mode == 'range':
            try:
                upto = int(payload.get('upto', 0))
            except (TypeError, ValueError):
                return JsonResponse({'ok': False, 'error': 'Invalid range value'}, status=400)
            if upto < 1:
                return JsonResponse({'ok': False, 'error': 'Range must be >= 1'}, status=400)
            user.has_full_access = False
            user.access_from_topic = None
            user.access_to_topic = None
            user.save(update_fields=['has_full_access', 'access_from_topic', 'access_to_topic'])
            user.allowed_topics.set(Topic.objects.filter(number__lte=upto))
            granted = True
        elif mode == 'clear':
            user.has_full_access = False
            user.access_from_topic = None
            user.access_to_topic = None
            user.save(update_fields=['has_full_access', 'access_from_topic', 'access_to_topic'])
            user.allowed_topics.clear()
            granted = False
        else:
            return JsonResponse({'ok': False, 'error': 'Unknown mode'}, status=400)

        approved_now = 0
        if granted:
            approved_now = AccessRequest.objects.filter(
                user=user,
                status=AccessRequest.STATUS_PENDING,
            ).update(
                status=AccessRequest.STATUS_APPROVED,
                reviewed_by=request.user,
                reviewed_at=timezone.now(),
            )

        topics = list(Topic.objects.order_by('number'))
        summary_text, badge_class, allowed_ids = self._summarize_user_access(user, topics)
        return JsonResponse({
            'ok': True,
            'has_full_access': user.has_full_access,
            'allowed_topic_ids': allowed_ids,
            'summary_text': summary_text,
            'badge_class': badge_class,
            'request_approved': approved_now > 0 or bool(granted),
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
        summary_text, badge_class, allowed_ids = self._summarize_user_access(obj, topics)

        catalog_html = ''
        if not getattr(self, '_catalog_emitted', False):
            self._catalog_emitted = True
            catalog_json = json.dumps(
                [
                    {
                        'id': t.id,
                        'number': t.number,
                        'title': f'Тема №{t.number}: {t.title_ru}',
                    }
                    for t in topics
                ],
                ensure_ascii=False,
            ).replace('</', '<\\/')
            catalog_html = mark_safe(
                f'<script id="topic-access-catalog" type="application/json">{catalog_json}</script>'
            )

        return format_html(
            '{}'
            '<div class="topic-access-cell" data-user-id="{}">'
            '<span class="topic-access-badge {}">{}</span>'
            '<button type="button" class="topic-access-open-btn" '
            'data-user-id="{}" '
            'data-user-name="{}" '
            'data-user-phone="{}" '
            'data-toggle-url="{}" '
            'data-has-full="{}" '
            'data-allowed-ids="{}">Настроить</button>'
            '</div>',
            catalog_html,
            obj.pk,
            badge_class,
            summary_text,
            obj.pk,
            obj.get_full_name(),
            obj.phone,
            toggle_url,
            '1' if obj.has_full_access else '0',
            json.dumps(allowed_ids),
        )

    @admin.display(description='Прогресс')
    def progress_display(self, obj: User) -> str:
        from courses.services import get_course_progress

        progress = get_course_progress(obj)
        pct = progress['percent']
        completed = progress['completed_topics']
        total = progress['total_topics']
        detail_url = reverse('admin_monitoring_student', args=[obj.pk])
        return format_html(
            '<a href="{}" title="Открыть мониторинг студента" class="mon-inline-link">'
            '<span class="font-weight-bold text-primary">{}%</span> '
            '<small class="text-muted">({}/{})</small>'
            '</a>',
            detail_url,
            pct,
            completed,
            total,
        )

    @admin.action(description='Выдать полный доступ ко всем темам')
    def grant_full_access(self, request, queryset):
        user_ids = list(queryset.values_list('id', flat=True))
        updated = queryset.update(has_full_access=True, access_from_topic=None, access_to_topic=None)
        AccessRequest.objects.filter(
            user_id__in=user_ids,
            status=AccessRequest.STATUS_PENDING,
        ).update(
            status=AccessRequest.STATUS_APPROVED,
            reviewed_by=request.user,
            reviewed_at=timezone.now(),
        )
        self.message_user(request, f'Полный доступ выдан пользователям: {updated}.', messages.SUCCESS)

    @admin.action(description='Закрыть весь доступ к темам')
    def revoke_access(self, request, queryset):
        for user in queryset:
            user.allowed_topics.clear()
        updated = queryset.update(has_full_access=False, access_from_topic=None, access_to_topic=None)
        self.message_user(request, f'Доступ закрыт пользователям: {updated}.', messages.WARNING)


@admin.register(AccessRequest)
class AccessRequestAdmin(admin.ModelAdmin):
    """Admin queue for student access requests with 1-click Approve / Reject controls."""

    list_display = ('user_display', 'status_badge', 'message_display', 'created_at', 'quick_actions_display')
    list_filter = ('status', 'created_at')
    search_fields = ('user__phone', 'user__first_name', 'user__last_name', 'message', 'admin_comment')
    ordering = ('-created_at',)
    readonly_fields = ('created_at', 'reviewed_at', 'reviewed_by')
    actions = ('approve_full_access', 'approve_topic_1', 'reject_requests')

    class Media:
        js = ('admin/js/topic_access.js',)

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related('user', 'reviewed_by')
            .prefetch_related('user__allowed_topics')
        )

    def changelist_view(self, request, extra_context=None):
        self._cached_topics = list(Topic.objects.order_by('number'))
        self._catalog_emitted = False
        return super().changelist_view(request, extra_context=extra_context)

    def get_urls(self):
        custom_urls = [
            path(
                'pending-summary/',
                self.admin_site.admin_view(self.pending_summary_view),
                name='accounts_accessrequest_pending_summary',
            ),
            path(
                '<int:request_id>/decide/',
                self.admin_site.admin_view(self.decide_request_view),
                name='accounts_accessrequest_decide',
            ),
        ]
        return custom_urls + super().get_urls()

    def pending_summary_view(self, request):
        """Return count and preview of pending access requests for the global Jazzmin banner."""
        pending_qs = AccessRequest.objects.filter(
            status=AccessRequest.STATUS_PENDING
        ).select_related('user')
        count = pending_qs.count()
        items = [
            {
                'id': r.pk,
                'name': r.user.get_full_name(),
                'phone': r.user.phone,
                'message': (r.message or '')[:120],
            }
            for r in pending_qs[:5]
        ]
        return JsonResponse({
            'ok': True,
            'count': count,
            'list_url': reverse('admin:accounts_accessrequest_changelist'),
            'requests': items,
        })

    @staticmethod
    def _status_badge_meta(status_val: str) -> tuple[str, str]:
        if status_val == AccessRequest.STATUS_APPROVED:
            return 'Одобрена', 'is-approved'
        if status_val == AccessRequest.STATUS_REJECTED:
            return 'Отклонена', 'is-rejected'
        return 'На рассмотрении', 'is-pending'

    def decide_request_view(self, request, request_id: int):
        """Approve (full or topics 1..N) or reject an access request via AJAX POST."""
        if request.method != 'POST':
            return JsonResponse({'ok': False, 'error': 'Method not allowed'}, status=405)

        req_obj = get_object_or_404(AccessRequest.objects.select_related('user'), pk=request_id)
        if not self.has_change_permission(request, req_obj):
            return JsonResponse({'ok': False, 'error': 'Permission denied'}, status=403)

        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse({'ok': False, 'error': 'Invalid JSON'}, status=400)

        decision = payload.get('decision')
        student = req_obj.user
        now = timezone.now()

        if decision == 'approve_full':
            student.has_full_access = True
            student.access_from_topic = None
            student.access_to_topic = None
            student.save(update_fields=['has_full_access', 'access_from_topic', 'access_to_topic'])
            req_obj.status = AccessRequest.STATUS_APPROVED
            req_obj.reviewed_at = now
            req_obj.reviewed_by = request.user
            req_obj.save(update_fields=['status', 'reviewed_at', 'reviewed_by'])
            note = 'Полный доступ выдан ✓'
        elif decision == 'approve_selected':
            raw_ids = payload.get('topic_ids', [])
            if not isinstance(raw_ids, list) or not raw_ids:
                return JsonResponse({'ok': False, 'error': 'Выберите хотя бы одну тему'}, status=400)
            try:
                topic_ids = [int(tid) for tid in raw_ids]
            except (TypeError, ValueError):
                return JsonResponse({'ok': False, 'error': 'Invalid topic IDs'}, status=400)
            selected_topics = list(Topic.objects.filter(id__in=topic_ids).order_by('number'))
            if not selected_topics:
                return JsonResponse({'ok': False, 'error': 'Темы не найдены'}, status=400)
            student.has_full_access = False
            student.access_from_topic = None
            student.access_to_topic = None
            student.save(update_fields=['has_full_access', 'access_from_topic', 'access_to_topic'])
            student.allowed_topics.set(selected_topics)
            req_obj.status = AccessRequest.STATUS_APPROVED
            req_obj.reviewed_at = now
            req_obj.reviewed_by = request.user
            req_obj.save(update_fields=['status', 'reviewed_at', 'reviewed_by'])
            all_topics = list(Topic.objects.order_by('number'))
            summary_text, _, _ = UserAdmin._summarize_user_access(student, all_topics)
            note = f'{summary_text} ✓'
        elif decision == 'approve_range':
            try:
                upto = int(payload.get('upto', 1))
            except (TypeError, ValueError):
                return JsonResponse({'ok': False, 'error': 'Invalid topic number'}, status=400)
            if upto < 1:
                return JsonResponse({'ok': False, 'error': 'Topic number must be >= 1'}, status=400)
            topics_qs = Topic.objects.filter(number__lte=upto)
            student.allowed_topics.add(*topics_qs)
            req_obj.status = AccessRequest.STATUS_APPROVED
            req_obj.reviewed_at = now
            req_obj.reviewed_by = request.user
            req_obj.save(update_fields=['status', 'reviewed_at', 'reviewed_by'])
            note = f'Открыты темы 1–{upto} ✓'
        elif decision == 'reject':
            admin_comment = str(payload.get('admin_comment', '')).strip()[:500]
            req_obj.status = AccessRequest.STATUS_REJECTED
            req_obj.admin_comment = admin_comment
            req_obj.reviewed_at = now
            req_obj.reviewed_by = request.user
            req_obj.save(update_fields=['status', 'admin_comment', 'reviewed_at', 'reviewed_by'])
            note = f'Отклонена ({admin_comment})' if admin_comment else 'Отклонена ✕'
        else:
            return JsonResponse({'ok': False, 'error': 'Unknown decision'}, status=400)

        label, badge_class = self._status_badge_meta(req_obj.status)
        return JsonResponse({
            'ok': True,
            'status': req_obj.status,
            'status_label': label,
            'badge_class': badge_class,
            'summary_note': note,
        })

    @admin.display(description='Студент')
    def user_display(self, obj: AccessRequest) -> str:
        user_url = reverse('admin:accounts_user_change', args=[obj.user_id])
        return format_html(
            '<a href="{}" style="font-weight:700;">{}</a><br><small class="text-muted">{}</small>',
            user_url,
            obj.user.get_full_name(),
            obj.user.phone,
        )

    @admin.display(description='Статус', ordering='status')
    def status_badge(self, obj: AccessRequest) -> str:
        label, badge_class = self._status_badge_meta(obj.status)
        return format_html(
            '<span class="ar-status-badge {}" data-request-id="{}">{}</span>',
            badge_class,
            obj.pk,
            label,
        )

    @admin.display(description='Сообщение')
    def message_display(self, obj: AccessRequest) -> str:
        return obj.message or format_html('<span class="text-muted">—</span>')

    @admin.display(description='Доступ и решение')
    def quick_actions_display(self, obj: AccessRequest) -> str:
        topics = getattr(self, '_cached_topics', None)
        if topics is None:
            topics = list(Topic.objects.order_by('number'))

        catalog_html = ''
        if not getattr(self, '_catalog_emitted', False):
            self._catalog_emitted = True
            catalog_json = json.dumps(
                [
                    {
                        'id': t.id,
                        'number': t.number,
                        'title': f'Тема №{t.number}: {t.title_ru}',
                    }
                    for t in topics
                ],
                ensure_ascii=False,
            ).replace('</', '<\\/')
            catalog_html = mark_safe(
                f'<script id="topic-access-catalog" type="application/json">{catalog_json}</script>'
            )

        summary_text, badge_class, allowed_ids = UserAdmin._summarize_user_access(obj.user, topics)
        toggle_url = reverse('admin:accounts_user_toggle_access', args=[obj.user_id])

        reject_btn = ''
        if obj.status == AccessRequest.STATUS_PENDING:
            decide_url = reverse('admin:accounts_accessrequest_decide', args=[obj.pk])
            reject_btn = format_html(
                '<button type="button" class="ar-decide-btn ar-btn-reject" '
                'data-decision="reject" data-decide-url="{}">✕ Отказать</button>',
                decide_url,
            )

        comment_html = ''
        if obj.status == AccessRequest.STATUS_REJECTED and obj.admin_comment:
            comment_html = format_html(
                '<div class="text-muted small" style="margin-top:0.2rem;">{}</div>',
                obj.admin_comment,
            )

        return format_html(
            '{}'
            '<div class="topic-access-cell ar-actions-wrap" data-user-id="{}" data-request-id="{}">'
            '<span class="topic-access-badge {}">{}</span>'
            '<button type="button" class="topic-access-open-btn" '
            'data-user-id="{}" '
            'data-user-name="{}" '
            'data-user-phone="{}" '
            'data-toggle-url="{}" '
            'data-has-full="{}" '
            'data-allowed-ids="{}">Настроить</button>'
            '{}'
            '</div>{}',
            catalog_html,
            obj.user_id,
            obj.pk,
            badge_class,
            summary_text,
            obj.user_id,
            obj.user.get_full_name(),
            obj.user.phone,
            toggle_url,
            '1' if obj.user.has_full_access else '0',
            json.dumps(allowed_ids),
            reject_btn,
            comment_html,
        )

    @admin.action(description='Одобрить (Полный доступ)')
    def approve_full_access(self, request, queryset):
        now = timezone.now()
        count = 0
        for req_obj in queryset.select_related('user'):
            student = req_obj.user
            student.has_full_access = True
            student.access_from_topic = None
            student.access_to_topic = None
            student.save(update_fields=['has_full_access', 'access_from_topic', 'access_to_topic'])
            req_obj.status = AccessRequest.STATUS_APPROVED
            req_obj.reviewed_at = now
            req_obj.reviewed_by = request.user
            req_obj.save(update_fields=['status', 'reviewed_at', 'reviewed_by'])
            count += 1
        self.message_user(request, f'Одобрено с полным доступом: {count}.', messages.SUCCESS)

    @admin.action(description='Одобрить (Открыть Тему №1)')
    def approve_topic_1(self, request, queryset):
        now = timezone.now()
        topic1 = Topic.objects.filter(number=1).first()
        count = 0
        for req_obj in queryset.select_related('user'):
            if topic1:
                req_obj.user.allowed_topics.add(topic1)
            req_obj.status = AccessRequest.STATUS_APPROVED
            req_obj.reviewed_at = now
            req_obj.reviewed_by = request.user
            req_obj.save(update_fields=['status', 'reviewed_at', 'reviewed_by'])
            count += 1
        self.message_user(request, f'Одобрено с открытием Темы №1: {count}.', messages.SUCCESS)

    @admin.action(description='Отклонить выбранные заявки')
    def reject_requests(self, request, queryset):
        updated = queryset.update(
            status=AccessRequest.STATUS_REJECTED,
            reviewed_at=timezone.now(),
            reviewed_by=request.user,
        )
        self.message_user(request, f'Отклонено заявок: {updated}.', messages.WARNING)
