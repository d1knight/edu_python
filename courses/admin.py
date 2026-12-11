"""Django Jazzmin admin configuration for Topics, Stages, Tasks, and User Progress."""

from django.contrib import admin
from django.utils.html import format_html

from courses.models import (
    HomeworkTask,
    Stage,
    StageTask,
    Topic,
    UserHomeworkTaskProgress,
    UserStageTaskProgress,
)


class StageInline(admin.StackedInline):
    """Inline editor for stages inside a Topic."""

    model = Stage
    extra = 0
    show_change_link = True
    classes = ('jazzmin-inline-card',)
    fieldsets = (
        ('Этап', {'fields': ('number',)}),
        ('Русский (RU)', {'fields': ('title_ru', 'theory_ru')}),
        ("O'zbekcha (UZ)", {'fields': ('title_uz', 'theory_uz')}),
        ('Qaraqalpaqsha (KAA)', {'fields': ('title_kaa', 'theory_kaa')}),
    )


class HomeworkTaskInline(admin.StackedInline):
    """Inline editor for homework tasks inside a Topic."""

    model = HomeworkTask
    extra = 0
    show_change_link = True
    classes = ('jazzmin-inline-card',)
    fieldsets = (
        ('Задание ДЗ', {'fields': ('number', 'task_type', 'code_snippet')}),
        ('Русский (RU)', {'fields': ('prompt_ru', 'code_snippet_ru', 'hint_ru', 'explanation_ru')}),
        ("O'zbekcha (UZ)", {'fields': ('prompt_uz', 'code_snippet_uz', 'hint_uz', 'explanation_uz')}),
        ('Qaraqalpaqsha (KAA)', {'fields': ('prompt_kaa', 'code_snippet_kaa', 'hint_kaa', 'explanation_kaa')}),
        ('Параметры и ответы (JSON)', {'fields': ('options', 'correct_answer')}),
    )


class StageTaskInline(admin.StackedInline):
    """Inline editor for the 10 tasks inside a Stage."""

    model = StageTask
    extra = 0
    show_change_link = True
    classes = ('jazzmin-inline-card',)
    fieldsets = (
        ('Задание этапа', {'fields': ('number', 'task_type', 'code_snippet')}),
        ('Русский (RU)', {'fields': ('prompt_ru', 'code_snippet_ru', 'hint_ru', 'explanation_ru')}),
        ("O'zbekcha (UZ)", {'fields': ('prompt_uz', 'code_snippet_uz', 'hint_uz', 'explanation_uz')}),
        ('Qaraqalpaqsha (KAA)', {'fields': ('prompt_kaa', 'code_snippet_kaa', 'hint_kaa', 'explanation_kaa')}),
        ('Параметры и ответы (JSON)', {'fields': ('options', 'correct_answer')}),
    )


@admin.register(Topic)
class TopicAdmin(admin.ModelAdmin):
    """Topic management grouped by RU / UZ / KAA with Stage & Homework inlines."""

    list_display = (
        'number',
        'topic_ru_display',
        'title_uz',
        'title_kaa',
        'stages_count',
        'homework_count',
        'is_published',
    )
    list_display_links = ('number', 'topic_ru_display')
    list_filter = ('is_published',)
    search_fields = ('number', 'title_ru', 'title_uz', 'title_kaa')
    ordering = ('number',)
    inlines = (StageInline, HomeworkTaskInline)

    fieldsets = (
        ('Основные параметры темы', {'fields': ('number', 'is_published')}),
        (
            'Русский (RU)',
            {
                'classes': ('lang-fieldset-ru',),
                'fields': ('title_ru', 'description_ru', 'homework_intro_ru'),
            },
        ),
        (
            "O'zbekcha (UZ)",
            {
                'classes': ('lang-fieldset-uz',),
                'fields': ('title_uz', 'description_uz', 'homework_intro_uz'),
            },
        ),
        (
            'Qaraqalpaqsha (KAA)',
            {
                'classes': ('lang-fieldset-kaa',),
                'fields': ('title_kaa', 'description_kaa', 'homework_intro_kaa'),
            },
        ),
    )

    @admin.display(description='Тема (RU)', ordering='number')
    def topic_ru_display(self, obj: Topic) -> str:
        return f'Тема №{obj.number}: {obj.title_ru}'

    @admin.display(description='Этапов')
    def stages_count(self, obj: Topic) -> int:
        return obj.stages.count()

    @admin.display(description='Заданий ДЗ')
    def homework_count(self, obj: Topic) -> int:
        return obj.homework_tasks.count()


@admin.register(Stage)
class StageAdmin(admin.ModelAdmin):
    """Stage management with language-grouped fieldsets and 10-task inline."""

    list_display = ('topic_label', 'number', 'title_ru', 'title_uz', 'tasks_count_badge')
    list_display_links = ('number', 'title_ru')
    list_filter = ('topic',)
    search_fields = ('title_ru', 'title_uz', 'title_kaa', 'topic__title_ru')
    ordering = ('topic__number', 'number')
    inlines = (StageTaskInline,)

    fieldsets = (
        ('Привязка к теме', {'fields': ('topic', 'number')}),
        (
            'Русский (RU)',
            {
                'classes': ('lang-fieldset-ru',),
                'fields': ('title_ru', 'theory_ru'),
            },
        ),
        (
            "O'zbekcha (UZ)",
            {
                'classes': ('lang-fieldset-uz',),
                'fields': ('title_uz', 'theory_uz'),
            },
        ),
        (
            'Qaraqalpaqsha (KAA)',
            {
                'classes': ('lang-fieldset-kaa',),
                'fields': ('title_kaa', 'theory_kaa'),
            },
        ),
        ('Примеры кода (JSON)', {'fields': ('code_examples',)}),
    )

    @admin.display(description='Тема', ordering='topic__number')
    def topic_label(self, obj: Stage) -> str:
        return f'Тема №{obj.topic.number}: {obj.topic.title_ru}'

    @admin.display(description='Заданий')
    def tasks_count_badge(self, obj: Stage) -> str:
        count = obj.tasks.count()
        badge_cls = 'bg-success text-white' if count == 10 else 'bg-warning text-dark'
        return format_html('<span class="badge {} px-2 py-1">{} / 10</span>', badge_cls, count)


@admin.register(StageTask)
class StageTaskAdmin(admin.ModelAdmin):
    """Individual StageTask admin with RU / UZ / KAA grouping."""

    list_display = ('stage', 'number', 'task_type', 'short_prompt_ru')
    list_filter = ('stage__topic', 'stage', 'task_type')
    search_fields = ('prompt_ru', 'prompt_uz', 'prompt_kaa')
    ordering = ('stage__topic__number', 'stage__number', 'number')

    fieldsets = (
        ('Основные параметры', {'fields': ('stage', 'number', 'task_type')}),
        (
            'Русский (RU)',
            {
                'classes': ('lang-fieldset-ru',),
                'fields': ('prompt_ru', 'code_snippet_ru', 'hint_ru', 'explanation_ru'),
            },
        ),
        (
            "O'zbekcha (UZ)",
            {
                'classes': ('lang-fieldset-uz',),
                'fields': ('prompt_uz', 'code_snippet_uz', 'hint_uz', 'explanation_uz'),
            },
        ),
        (
            'Qaraqalpaqsha (KAA)',
            {
                'classes': ('lang-fieldset-kaa',),
                'fields': ('prompt_kaa', 'code_snippet_kaa', 'hint_kaa', 'explanation_kaa'),
            },
        ),
        ('Код и автопроверка', {'fields': ('code_snippet', 'options', 'correct_answer')}),
    )

    @admin.display(description='Условие (RU)')
    def short_prompt_ru(self, obj: StageTask) -> str:
        return obj.prompt_ru[:80] + ('…' if len(obj.prompt_ru) > 80 else '')


@admin.register(HomeworkTask)
class HomeworkTaskAdmin(admin.ModelAdmin):
    """Individual HomeworkTask admin with RU / UZ / KAA grouping."""

    list_display = ('topic', 'number', 'task_type', 'short_prompt_ru')
    list_filter = ('topic', 'task_type')
    search_fields = ('prompt_ru', 'prompt_uz', 'prompt_kaa')
    ordering = ('topic__number', 'number')

    fieldsets = (
        ('Основные параметры', {'fields': ('topic', 'number', 'task_type')}),
        (
            'Русский (RU)',
            {
                'classes': ('lang-fieldset-ru',),
                'fields': ('prompt_ru', 'code_snippet_ru', 'hint_ru', 'explanation_ru'),
            },
        ),
        (
            "O'zbekcha (UZ)",
            {
                'classes': ('lang-fieldset-uz',),
                'fields': ('prompt_uz', 'code_snippet_uz', 'hint_uz', 'explanation_uz'),
            },
        ),
        (
            'Qaraqalpaqsha (KAA)',
            {
                'classes': ('lang-fieldset-kaa',),
                'fields': ('prompt_kaa', 'code_snippet_kaa', 'hint_kaa', 'explanation_kaa'),
            },
        ),
        ('Код и автопроверка', {'fields': ('code_snippet', 'options', 'correct_answer')}),
    )

    @admin.display(description='Условие (RU)')
    def short_prompt_ru(self, obj: HomeworkTask) -> str:
        return obj.prompt_ru[:80] + ('…' if len(obj.prompt_ru) > 80 else '')


@admin.register(UserStageTaskProgress)
class UserStageTaskProgressAdmin(admin.ModelAdmin):
    """Inspect student progress and mistakes on stage tasks."""

    list_display = (
        'user',
        'task',
        'is_completed',
        'attempts',
        'wrong_attempts',
        'last_error_preview',
        'last_error_at',
        'completed_at',
        'updated_at',
    )
    list_filter = ('is_completed', 'task__stage__topic', 'task__stage')
    search_fields = ('user__phone', 'user__first_name', 'user__last_name', 'last_error')
    readonly_fields = ('last_error_at', 'updated_at')

    @admin.display(description='Последняя ошибка')
    def last_error_preview(self, obj: UserStageTaskProgress) -> str:
        if not obj.last_error:
            return '—'
        return obj.last_error[:70] + ('…' if len(obj.last_error) > 70 else '')


@admin.register(UserHomeworkTaskProgress)
class UserHomeworkTaskProgressAdmin(admin.ModelAdmin):
    """Inspect student progress and mistakes on homework tasks."""

    list_display = (
        'user',
        'task',
        'is_completed',
        'attempts',
        'wrong_attempts',
        'last_error_preview',
        'last_error_at',
        'completed_at',
        'updated_at',
    )
    list_filter = ('is_completed', 'task__topic')
    search_fields = ('user__phone', 'user__first_name', 'user__last_name', 'last_error')
    readonly_fields = ('last_error_at', 'updated_at')

    @admin.display(description='Последняя ошибка')
    def last_error_preview(self, obj: UserHomeworkTaskProgress) -> str:
        if not obj.last_error:
            return '—'
        return obj.last_error[:70] + ('…' if len(obj.last_error) > 70 else '')
