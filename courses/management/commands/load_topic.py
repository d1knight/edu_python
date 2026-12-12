"""Idempotent loader for a single Topic JSON file."""

from __future__ import annotations

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from courses.models import BaseTask, HomeworkTask, Stage, StageTask, Topic

VALID_TASK_TYPES = {
    BaseTask.TASK_MULTIPLE_CHOICE,
    BaseTask.TASK_OUTPUT_PREDICT,
    BaseTask.TASK_FILL_BLANK,
    BaseTask.TASK_CODE,
}


def _require_lang_dict(obj: dict, field_name: str, context: str) -> dict:
    value = obj.get(field_name)
    if not isinstance(value, dict):
        raise CommandError(f'{context}: field "{field_name}" must be an object with ru, uz, kaa keys.')
    for lang_key in ('ru', 'uz', 'kaa'):
        if not str(value.get(lang_key, '')).strip():
            raise CommandError(f'{context}: "{field_name}.{lang_key}" is required and cannot be empty.')
    return value


def _optional_lang_dict(obj: dict, field_name: str) -> dict:
    value = obj.get(field_name) or {}
    if not isinstance(value, dict):
        return {'ru': '', 'uz': '', 'kaa': ''}
    return {
        'ru': str(value.get('ru', '')),
        'uz': str(value.get('uz', '')),
        'kaa': str(value.get('kaa', '')),
    }


def _extract_code_snippets(task_data: dict) -> dict:
    """Support either a single string or a localized {ru, uz, kaa} dict for `code_snippet`."""
    raw = task_data.get('code_snippet')
    if isinstance(raw, dict):
        ru = str(raw.get('ru', ''))
        uz = str(raw.get('uz', ''))
        kaa = str(raw.get('kaa', ''))
        return {
            'code_snippet': ru,
            'code_snippet_ru': ru,
            'code_snippet_uz': uz,
            'code_snippet_kaa': kaa,
        }
    common = str(raw or '')
    return {
        'code_snippet': common,
        'code_snippet_ru': '',
        'code_snippet_uz': '',
        'code_snippet_kaa': '',
    }


def _normalize_task_options(raw_options: dict | None) -> dict:
    """Normalize multiple-choice options so every choice has flat `text_ru`, `text_uz`, `text_kaa`."""
    if not isinstance(raw_options, dict):
        return {}
    options = dict(raw_options)
    choices = options.get('choices')
    if isinstance(choices, list):
        normalized_choices = []
        for choice in choices:
            if not isinstance(choice, dict):
                continue
            item = dict(choice)
            nested_text = item.pop('text', None)
            if isinstance(nested_text, dict):
                for lang_code in ('ru', 'uz', 'kaa'):
                    if not item.get(f'text_{lang_code}') and lang_code in nested_text:
                        item[f'text_{lang_code}'] = str(nested_text[lang_code])
            elif isinstance(nested_text, str) and nested_text:
                for lang_code in ('ru', 'uz', 'kaa'):
                    item.setdefault(f'text_{lang_code}', nested_text)
            normalized_choices.append(item)
        options['choices'] = normalized_choices
    return options


def _validate_task_payload(task_data: dict, expected_number: int, context: str) -> None:
    if task_data.get('number') != expected_number:
        raise CommandError(f'{context}: expected task number={expected_number}, got {task_data.get("number")}.')
    task_type = task_data.get('task_type')
    if task_type not in VALID_TASK_TYPES:
        raise CommandError(f'{context}: invalid task_type "{task_type}".')
    _require_lang_dict(task_data, 'prompt', context)


def load_topic_from_file(file_path: Path) -> Topic:
    """Validate and idempotently load/update a single Topic JSON file without touching other topics."""
    if not file_path.exists():
        raise CommandError(f'Topic file not found: {file_path}')

    try:
        data = json.loads(file_path.read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        raise CommandError(f'Invalid JSON in {file_path}: {exc}') from exc

    number = data.get('number')
    if not isinstance(number, int) or number < 1:
        raise CommandError(f'{file_path}: "number" must be a positive integer.')

    title = _require_lang_dict(data, 'title', str(file_path))
    description = _optional_lang_dict(data, 'description')
    homework_intro = _optional_lang_dict(data, 'homework_intro')

    stages_data = data.get('stages')
    if not isinstance(stages_data, list) or not stages_data:
        raise CommandError(f'{file_path}: "stages" must be a non-empty list.')

    homework_data = data.get('homework')
    if not isinstance(homework_data, list) or len(homework_data) < 5:
        raise CommandError(f'{file_path}: "homework" must contain at least 5 tasks.')

    for idx, stage_data in enumerate(stages_data, start=1):
        ctx = f'{file_path} stage #{idx}'
        if stage_data.get('number') != idx:
            raise CommandError(f'{ctx}: expected stage number={idx}, got {stage_data.get("number")}.')
        _require_lang_dict(stage_data, 'title', ctx)
        _require_lang_dict(stage_data, 'theory', ctx)
        tasks_data = stage_data.get('tasks')
        if not isinstance(tasks_data, list) or len(tasks_data) != 10:
            count = len(tasks_data) if isinstance(tasks_data, list) else 0
            raise CommandError(f'{ctx}: each stage must have exactly 10 tasks (found {count}).')
        for t_idx, task_data in enumerate(tasks_data, start=1):
            _validate_task_payload(task_data, t_idx, f'{ctx} task #{t_idx}')

    for h_idx, hw_data in enumerate(homework_data, start=1):
        _validate_task_payload(hw_data, h_idx, f'{file_path} homework #{h_idx}')

    with transaction.atomic():
        topic, _ = Topic.objects.update_or_create(
            number=number,
            defaults={
                'title_ru': title['ru'],
                'title_uz': title['uz'],
                'title_kaa': title['kaa'],
                'description_ru': description['ru'],
                'description_uz': description['uz'],
                'description_kaa': description['kaa'],
                'homework_intro_ru': homework_intro['ru'],
                'homework_intro_uz': homework_intro['uz'],
                'homework_intro_kaa': homework_intro['kaa'],
                'is_published': bool(data.get('is_published', True)),
            },
        )

        stage_numbers = []
        for stage_data in stages_data:
            s_num = stage_data['number']
            stage_numbers.append(s_num)
            s_title = stage_data['title']
            s_theory = stage_data['theory']

            stage, _ = Stage.objects.update_or_create(
                topic=topic,
                number=s_num,
                defaults={
                    'title_ru': s_title['ru'],
                    'title_uz': s_title['uz'],
                    'title_kaa': s_title['kaa'],
                    'theory_ru': s_theory['ru'],
                    'theory_uz': s_theory['uz'],
                    'theory_kaa': s_theory['kaa'],
                    'code_examples': stage_data.get('code_examples') or [],
                },
            )

            task_numbers = []
            for task_data in stage_data['tasks']:
                t_num = task_data['number']
                task_numbers.append(t_num)
                prompt = task_data['prompt']
                hint = _optional_lang_dict(task_data, 'hint')
                explanation = _optional_lang_dict(task_data, 'explanation')
                snippets = _extract_code_snippets(task_data)

                StageTask.objects.update_or_create(
                    stage=stage,
                    number=t_num,
                    defaults={
                        'task_type': task_data['task_type'],
                        'prompt_ru': prompt['ru'],
                        'prompt_uz': prompt['uz'],
                        'prompt_kaa': prompt['kaa'],
                        'hint_ru': hint['ru'],
                        'hint_uz': hint['uz'],
                        'hint_kaa': hint['kaa'],
                        'explanation_ru': explanation['ru'],
                        'explanation_uz': explanation['uz'],
                        'explanation_kaa': explanation['kaa'],
                        **snippets,
                        'options': _normalize_task_options(task_data.get('options')),
                        'correct_answer': task_data.get('correct_answer') or {},
                    },
                )
            StageTask.objects.filter(stage=stage).exclude(number__in=task_numbers).delete()

        Stage.objects.filter(topic=topic).exclude(number__in=stage_numbers).delete()

        hw_numbers = []
        for hw_data in homework_data:
            h_num = hw_data['number']
            hw_numbers.append(h_num)
            prompt = hw_data['prompt']
            hint = _optional_lang_dict(hw_data, 'hint')
            explanation = _optional_lang_dict(hw_data, 'explanation')
            snippets = _extract_code_snippets(hw_data)

            HomeworkTask.objects.update_or_create(
                topic=topic,
                number=h_num,
                defaults={
                    'task_type': hw_data['task_type'],
                    'prompt_ru': prompt['ru'],
                    'prompt_uz': prompt['uz'],
                    'prompt_kaa': prompt['kaa'],
                    'hint_ru': hint['ru'],
                    'hint_uz': hint['uz'],
                    'hint_kaa': hint['kaa'],
                    'explanation_ru': explanation['ru'],
                    'explanation_uz': explanation['uz'],
                    'explanation_kaa': explanation['kaa'],
                    **snippets,
                    'options': _normalize_task_options(hw_data.get('options')),
                    'correct_answer': hw_data.get('correct_answer') or {},
                },
            )
        HomeworkTask.objects.filter(topic=topic).exclude(number__in=hw_numbers).delete()

    return topic


class Command(BaseCommand):
    """Load or update a single topic JSON file idempotently."""

    help = 'Idempotently load or update a single topic JSON file (preserves other topics and user progress).'

    def add_arguments(self, parser):
        parser.add_argument('json_path', type=str, help='Path to topic JSON file, e.g. data/topics/topic_01.json')

    def handle(self, *args, **options):
        file_path = Path(options['json_path'])
        topic = load_topic_from_file(file_path)
        self.stdout.write(
            self.style.SUCCESS(
                f'Loaded {topic} ({topic.stages.count()} stages, {topic.homework_tasks.count()} homework tasks).'
            )
        )
