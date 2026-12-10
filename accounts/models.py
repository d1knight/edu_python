"""Custom User model with phone login, avatar initials fallback, and admin access rules."""

from __future__ import annotations

import re

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models

from core.i18n import DEFAULT_LANGUAGE, LANGUAGE_CHOICES, get_translations

_AVATAR_PALETTE = [
    '#4f46e5',
    '#0284c7',
    '#059669',
    '#7c3aed',
    '#db2777',
    '#d97706',
    '#0f766e',
]


def normalize_phone(raw_phone: str) -> str:
    """Normalize a phone number to a canonical format (+ and digits only)."""
    if not raw_phone:
        return ''
    cleaned = re.sub(r'[\s\-\(\)\.]+', '', raw_phone.strip())
    if cleaned.startswith('00'):
        cleaned = '+' + cleaned[2:]
    has_plus = cleaned.startswith('+')
    digits = re.sub(r'\D', '', cleaned)
    if not digits:
        return ''
    return ('+' + digits) if has_plus else ('+' + digits)


def is_valid_phone(normalized_phone: str) -> bool:
    """Validate that a normalized phone has between 7 and 15 digits."""
    digits = re.sub(r'\D', '', normalized_phone or '')
    return 7 <= len(digits) <= 15


class UserManager(BaseUserManager):
    """Manager for phone-authenticated User model."""

    def create_user(self, phone: str, first_name: str, last_name: str, password: str | None = None, **extra_fields):
        normalized = normalize_phone(phone)
        if not normalized or not is_valid_phone(normalized):
            raise ValueError('A valid phone number (7-15 digits) is required.')
        if not first_name or not first_name.strip():
            raise ValueError('First name is required.')
        if not last_name or not last_name.strip():
            raise ValueError('Last name is required.')

        extra_fields.setdefault('is_active', True)
        extra_fields.setdefault('has_full_access', False)
        user = self.model(
            phone=normalized,
            first_name=first_name.strip(),
            last_name=last_name.strip(),
            **extra_fields,
        )
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, phone: str, first_name: str, last_name: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('has_full_access', True)
        extra_fields.setdefault('is_active', True)

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')

        return self.create_user(phone, first_name, last_name, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Student/Admin user identified by unique phone number."""

    phone = models.CharField('Номер телефона', max_length=20, unique=True)
    first_name = models.CharField('Имя', max_length=100)
    last_name = models.CharField('Фамилия', max_length=100)
    avatar = models.ImageField('Фото профиля', upload_to='avatars/', blank=True, null=True)
    preferred_language = models.CharField(
        'Язык интерфейса',
        max_length=5,
        choices=LANGUAGE_CHOICES,
        default=DEFAULT_LANGUAGE,
    )

    # Admin-granted course access controls
    has_full_access = models.BooleanField(
        'Полный доступ ко всем темам',
        default=False,
    )
    allowed_topics = models.ManyToManyField(
        'courses.Topic',
        blank=True,
        related_name='allowed_users',
        verbose_name='Открытые темы',
        help_text='Отметьте галочками темы, доступные этому студенту.',
    )
    access_from_topic = models.PositiveIntegerField(
        'Доступ с темы №',
        null=True,
        blank=True,
        help_text='Начальный номер темы при частичном доступе (например, 1).',
    )
    access_to_topic = models.PositiveIntegerField(
        'Доступ по тему №',
        null=True,
        blank=True,
        help_text='Конечный номер темы при частичном доступе (например, 3 или 7).',
    )

    is_active = models.BooleanField('Активен', default=True)
    is_staff = models.BooleanField('Доступ в админку', default=False)
    date_joined = models.DateTimeField('Дата регистрации', auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = 'phone'
    REQUIRED_FIELDS = ['first_name', 'last_name']

    class Meta:
        verbose_name = 'Пользователь'
        verbose_name_plural = 'Пользователи'
        ordering = ['-date_joined']

    def __str__(self) -> str:
        return f'{self.get_full_name()} ({self.phone})'

    def clean(self) -> None:
        super().clean()
        if self.phone:
            self.phone = normalize_phone(self.phone)
        if self.access_to_topic is not None and self.access_from_topic is None:
            self.access_from_topic = 1
        if self.access_from_topic is not None and self.access_from_topic < 1:
            raise ValidationError({'access_from_topic': 'Номер начальной темы должен быть >= 1.'})
        if self.access_to_topic is not None and self.access_to_topic < 1:
            raise ValidationError({'access_to_topic': 'Номер конечной темы должен быть >= 1.'})
        if (
            self.access_from_topic is not None
            and self.access_to_topic is not None
            and self.access_from_topic > self.access_to_topic
        ):
            raise ValidationError({'access_to_topic': 'Конечная тема не может быть меньше начальной.'})

    def get_full_name(self) -> str:
        return f'{self.first_name} {self.last_name}'.strip()

    def get_short_name(self) -> str:
        return self.first_name

    def get_initials(self) -> str:
        first = (self.first_name or '').strip()[:1].upper()
        last = (self.last_name or '').strip()[:1].upper()
        initials = f'{first}{last}'
        return initials or 'PB'

    def get_avatar_color(self) -> str:
        seed = sum(ord(ch) for ch in (self.phone or self.first_name or 'PB'))
        return _AVATAR_PALETTE[seed % len(_AVATAR_PALETTE)]

    def has_any_access(self) -> bool:
        """Return True if admin granted full access, checked topics, or a valid topic range."""
        if self.has_full_access:
            return True
        if self.pk is not None and self.allowed_topics.exists():
            return True
        return self.access_from_topic is not None or self.access_to_topic is not None

    def has_admin_access_to_topic(self, topic_number: int) -> bool:
        """Check Lock 1: whether admin has enabled access for this topic number."""
        if self.has_full_access:
            return True
        if self.pk is not None and self.allowed_topics.filter(number=topic_number).exists():
            return True
        if self.access_from_topic is None and self.access_to_topic is None:
            return False
        start = self.access_from_topic or 1
        end = self.access_to_topic
        if end is None:
            return topic_number >= start
        return start <= topic_number <= end

    def get_access_summary(self, lang: str = DEFAULT_LANGUAGE) -> str:
        """Return localized human-readable access description."""
        t = get_translations(lang)
        if self.has_full_access:
            return t['access_summary_full']
        if self.pk is not None:
            topic_nums = list(self.allowed_topics.order_by('number').values_list('number', flat=True))
            if topic_nums:
                topics_str = ', '.join(f'№{n}' for n in topic_nums)
                return t['access_summary_topics'].format(topics=topics_str)
        if self.access_from_topic is not None or self.access_to_topic is not None:
            start = self.access_from_topic or 1
            end = self.access_to_topic if self.access_to_topic is not None else '∞'
            return t['access_summary_range'].format(from_topic=start, to_topic=end)
        return t['access_summary_none']


class AccessRequest(models.Model):
    """Student request for course access, reviewed by admin (approve or reject)."""

    STATUS_PENDING = 'pending'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'На рассмотрении'),
        (STATUS_APPROVED, 'Одобрена'),
        (STATUS_REJECTED, 'Отклонена'),
    ]

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='access_requests',
        verbose_name='Студент',
    )
    status = models.CharField(
        'Статус',
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
    )
    message = models.TextField('Сообщение студента', blank=True)
    admin_comment = models.TextField('Комментарий администратора', blank=True)
    created_at = models.DateTimeField('Дата заявки', auto_now_add=True)
    reviewed_at = models.DateTimeField('Дата решения', null=True, blank=True)
    reviewed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='reviewed_access_requests',
        verbose_name='Рассмотрел',
    )

    class Meta:
        verbose_name = 'Заявка на доступ'
        verbose_name_plural = 'Заявки на доступ'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.user.get_full_name()} ({self.get_status_display()})'
