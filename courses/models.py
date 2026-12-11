"""Course structure and user progress models for Python Basic."""

from __future__ import annotations

from django.conf import settings
from django.db import models

from core.i18n import (
    DEFAULT_LANGUAGE,
    format_stage_title,
    format_topic_number,
    format_topic_title,
    normalize_lang,
)


class LocalizedMixin:
    """Helper mixin to read `*_ru`, `*_uz`, `*_kaa` fields cleanly."""

    def get_localized(self, field_prefix: str, lang: str = DEFAULT_LANGUAGE) -> str:
        code = normalize_lang(lang)
        value = getattr(self, f'{field_prefix}_{code}', '') or ''
        if value:
            return value
        for fallback in ('ru', 'uz', 'kaa'):
            candidate = getattr(self, f'{field_prefix}_{fallback}', '') or ''
            if candidate:
                return candidate
        return ''


class Topic(LocalizedMixin, models.Model):
    """A numbered course topic containing Stages and Homework."""

    number = models.PositiveIntegerField('Номер темы', unique=True)

    title_ru = models.CharField('Название (RU)', max_length=255)
    title_uz = models.CharField('Название (UZ)', max_length=255)
    title_kaa = models.CharField('Название (KAA)', max_length=255)

    description_ru = models.TextField('Описание (RU)', blank=True, default='')
    description_uz = models.TextField('Описание (UZ)', blank=True, default='')
    description_kaa = models.TextField('Описание (KAA)', blank=True, default='')

    homework_intro_ru = models.TextField('Введение к ДЗ (RU)', blank=True, default='')
    homework_intro_uz = models.TextField('Введение к ДЗ (UZ)', blank=True, default='')
    homework_intro_kaa = models.TextField('Введение к ДЗ (KAA)', blank=True, default='')

    is_published = models.BooleanField('Опубликована', default=True)
    created_at = models.DateTimeField('Создана', auto_now_add=True)
    updated_at = models.DateTimeField('Обновлена', auto_now=True)

    class Meta:
        verbose_name = 'Тема'
        verbose_name_plural = 'Темы курса'
        ordering = ['number']

    def __str__(self) -> str:
        return f'Тема №{self.number}: {self.title_ru}'

    def get_number_label(self, lang: str = DEFAULT_LANGUAGE) -> str:
        return format_topic_number(self.number, lang)

    def get_display_title(self, lang: str = DEFAULT_LANGUAGE) -> str:
        title = self.get_localized('title', lang)
        return format_topic_title(self.number, title, lang)


class Stage(LocalizedMixin, models.Model):
    """A numbered learning stage inside a Topic (theory + 10 tasks)."""

    topic = models.ForeignKey(
        Topic,
        on_delete=models.CASCADE,
        related_name='stages',
        verbose_name='Тема',
    )
    number = models.PositiveIntegerField('Номер этапа')

    title_ru = models.CharField('Название (RU)', max_length=255)
    title_uz = models.CharField('Название (UZ)', max_length=255)
    title_kaa = models.CharField('Название (KAA)', max_length=255)

    theory_ru = models.TextField('Теория (RU)')
    theory_uz = models.TextField('Теория (UZ)')
    theory_kaa = models.TextField('Теория (KAA)')

    code_examples = models.JSONField(
        'Примеры кода',
        default=list,
        blank=True,
        help_text='Список объектов {title_ru, title_uz, title_kaa, code, output}.',
    )

    class Meta:
        verbose_name = 'Этап'
        verbose_name_plural = 'Этапы тем'
        ordering = ['topic__number', 'number']
        unique_together = [('topic', 'number')]

    def __str__(self) -> str:
        return f'Тема №{self.topic.number} — Этап {self.number}: {self.title_ru}'

    def get_display_title(self, lang: str = DEFAULT_LANGUAGE) -> str:
        title = self.get_localized('title', lang)
        return format_stage_title(self.number, title, lang)


class BaseTask(LocalizedMixin, models.Model):
    """Shared structure for StageTask and HomeworkTask."""

    TASK_MULTIPLE_CHOICE = 'multiple_choice'
    TASK_OUTPUT_PREDICT = 'output_predict'
    TASK_FILL_BLANK = 'fill_blank'
    TASK_CODE = 'code'

    TASK_TYPES = [
        (TASK_MULTIPLE_CHOICE, 'Тест (выбор ответа)'),
        (TASK_OUTPUT_PREDICT, 'Ввод результата работы кода'),
        (TASK_FILL_BLANK, 'Заполнение пропуска'),
        (TASK_CODE, 'Написание Python-кода'),
    ]

    number = models.PositiveIntegerField('Номер задания')
    task_type = models.CharField('Тип задания', max_length=32, choices=TASK_TYPES)

    prompt_ru = models.TextField('Условие (RU)')
    prompt_uz = models.TextField('Условие (UZ)')
    prompt_kaa = models.TextField('Условие (KAA)')

    hint_ru = models.TextField('Подсказка (RU)', blank=True, default='')
    hint_uz = models.TextField('Подсказка (UZ)', blank=True, default='')
    hint_kaa = models.TextField('Подсказка (KAA)', blank=True, default='')

    explanation_ru = models.TextField('Пояснение (RU)', blank=True, default='')
    explanation_uz = models.TextField('Пояснение (UZ)', blank=True, default='')
    explanation_kaa = models.TextField('Пояснение (KAA)', blank=True, default='')

    code_snippet = models.TextField('Фрагмент/шаблон кода (общий)', blank=True, default='')
    code_snippet_ru = models.TextField('Фрагмент/шаблон кода (RU)', blank=True, default='')
    code_snippet_uz = models.TextField('Фрагмент/шаблон кода (UZ)', blank=True, default='')
    code_snippet_kaa = models.TextField('Фрагмент/шаблон кода (KAA)', blank=True, default='')
    options = models.JSONField(
        'Параметры задания (варианты / пропуски / стартовый код)',
        default=dict,
        blank=True,
    )
    correct_answer = models.JSONField(
        'Эталонный ответ / тесты',
        default=dict,
        blank=True,
    )

    class Meta:
        abstract = True
        ordering = ['number']

    def get_code_snippet(self, lang: str = DEFAULT_LANGUAGE) -> str:
        """Return localized code snippet if provided, otherwise fall back to common snippet."""
        code = normalize_lang(lang)
        localized = getattr(self, f'code_snippet_{code}', '') or ''
        if localized:
            return localized
        if self.code_snippet:
            return self.code_snippet
        for fallback in ('ru', 'uz', 'kaa'):
            candidate = getattr(self, f'code_snippet_{fallback}', '') or ''
            if candidate:
                return candidate
        return ''

    def get_starter_code(self, lang: str = DEFAULT_LANGUAGE) -> str:
        """Return localized starter code for `code` tasks."""
        code = normalize_lang(lang)
        starter = (self.options or {}).get('starter_code', '')
        if isinstance(starter, dict):
            return starter.get(code) or starter.get('ru') or starter.get('uz') or starter.get('kaa') or ''
        return str(starter or '')

    def get_correct_config(self, lang: str = DEFAULT_LANGUAGE) -> dict:
        """Merge base `correct_answer` with language-specific overrides under `by_lang`."""
        code = normalize_lang(lang)
        raw = self.correct_answer or {}
        merged = {k: v for k, v in raw.items() if k != 'by_lang'}
        by_lang = raw.get('by_lang')
        if isinstance(by_lang, dict):
            lang_cfg = by_lang.get(code) or by_lang.get('ru')
            if isinstance(lang_cfg, dict):
                merged.update(lang_cfg)
        return merged


class StageTask(BaseTask):
    """One of the 10 tasks belonging strictly to a specific Stage."""

    stage = models.ForeignKey(
        Stage,
        on_delete=models.CASCADE,
        related_name='tasks',
        verbose_name='Этап',
    )

    class Meta:
        verbose_name = 'Задание этапа'
        verbose_name_plural = 'Задания этапов'
        ordering = ['stage__topic__number', 'stage__number', 'number']
        unique_together = [('stage', 'number')]

    def __str__(self) -> str:
        return f'Т{self.stage.topic.number}.Э{self.stage.number} №{self.number} ({self.task_type})'


class HomeworkTask(BaseTask):
    """Homework task at the end of a Topic (minimum 5 per topic)."""

    topic = models.ForeignKey(
        Topic,
        on_delete=models.CASCADE,
        related_name='homework_tasks',
        verbose_name='Тема',
    )

    class Meta:
        verbose_name = 'Домашнее задание'
        verbose_name_plural = 'Домашние задания'
        ordering = ['topic__number', 'number']
        unique_together = [('topic', 'number')]

    def __str__(self) -> str:
        return f'Т{self.topic.number}.ДЗ №{self.number} ({self.task_type})'


class UserStageTaskProgress(models.Model):
    """Per-user completion record for a StageTask."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='stage_task_progress',
        verbose_name='Студент',
    )
    task = models.ForeignKey(
        StageTask,
        on_delete=models.CASCADE,
        related_name='user_progress',
        verbose_name='Задание этапа',
    )
    is_completed = models.BooleanField('Выполнено', default=False)
    submitted_answer = models.JSONField('Последний ответ', default=dict, blank=True)
    attempts = models.PositiveIntegerField('Попытки', default=0)
    wrong_attempts = models.PositiveIntegerField('Ошибки', default=0)
    last_error = models.TextField('Последняя ошибка', blank=True, default='')
    last_error_at = models.DateTimeField('Дата последней ошибки', null=True, blank=True)
    completed_at = models.DateTimeField('Дата выполнения', null=True, blank=True)
    updated_at = models.DateTimeField('Обновлено', auto_now=True)

    class Meta:
        verbose_name = 'Прогресс задания этапа'
        verbose_name_plural = 'Прогресс заданий этапов'
        unique_together = [('user', 'task')]

    def __str__(self) -> str:
        state = '✓' if self.is_completed else '…'
        return f'{self.user.phone} — {self.task} [{state}]'


class UserHomeworkTaskProgress(models.Model):
    """Per-user completion record for a HomeworkTask."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='homework_task_progress',
        verbose_name='Студент',
    )
    task = models.ForeignKey(
        HomeworkTask,
        on_delete=models.CASCADE,
        related_name='user_progress',
        verbose_name='Домашнее задание',
    )
    is_completed = models.BooleanField('Выполнено', default=False)
    submitted_answer = models.JSONField('Последний ответ', default=dict, blank=True)
    attempts = models.PositiveIntegerField('Попытки', default=0)
    wrong_attempts = models.PositiveIntegerField('Ошибки', default=0)
    last_error = models.TextField('Последняя ошибка', blank=True, default='')
    last_error_at = models.DateTimeField('Дата последней ошибки', null=True, blank=True)
    completed_at = models.DateTimeField('Дата выполнения', null=True, blank=True)
    updated_at = models.DateTimeField('Обновлено', auto_now=True)

    class Meta:
        verbose_name = 'Прогресс домашнего задания'
        verbose_name_plural = 'Прогресс домашних заданий'
        unique_together = [('user', 'task')]

    def __str__(self) -> str:
        state = '✓' if self.is_completed else '…'
        return f'{self.user.phone} — {self.task} [{state}]'
