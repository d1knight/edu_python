"""Course views, double-lock enforcement, and AJAX task submission endpoints."""

from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from core.i18n import (
    DEFAULT_LANGUAGE,
    format_topic_celebration,
    get_translations,
    pick_stage_celebration,
)
from courses.models import (
    BaseTask,
    HomeworkTask,
    Stage,
    StageTask,
    Topic,
    UserHomeworkTaskProgress,
    UserStageTaskProgress,
)
from courses.services import (
    get_course_progress,
    get_dashboard_topics,
    get_homework_access,
    get_homework_progress,
    get_stage_access,
    get_stage_progress,
    get_topic_access,
    get_topic_progress,
    get_user_snapshot,
)
from courses.validators import evaluate_task_submission


def _format_lock_reason(access_info: dict, lang: str) -> str:
    t = get_translations(lang)
    key = access_info.get('reason_key', 'lock_no_access')
    template = t.get(key, t['lock_no_access'])
    blocking_topic = access_info.get('blocking_topic')
    blocking_stage = access_info.get('blocking_stage')
    topic_label = blocking_topic.get_display_title(lang) if blocking_topic else ''
    stage_label = blocking_stage.get_display_title(lang) if blocking_stage else ''
    return template.format(topic=topic_label, stage=stage_label)


def _pick_localized_mapping_value(mapping: dict, key: str, lang: str) -> str:
    """Resolve either `{key}_{lang}` flat keys or nested `{key: {ru, uz, kaa}}` dicts safely."""
    if not isinstance(mapping, dict):
        return ''
    for candidate_key in (f'{key}_{lang}', f'{key}_ru', f'{key}_uz', f'{key}_kaa'):
        val = mapping.get(candidate_key)
        if isinstance(val, str) and val:
            return val
    raw = mapping.get(key)
    if isinstance(raw, dict):
        for lang_code in (lang, 'ru', 'uz', 'kaa'):
            val = raw.get(lang_code)
            if isinstance(val, str) and val:
                return val
        return ''
    return str(raw) if raw is not None else ''


def _serialize_task_for_template(task: BaseTask, progress_obj, lang: str) -> dict:
    """Prepare safe task payload for rendering (never expose non-code correct answers)."""
    t = get_translations(lang)
    options_cfg = task.options or {}
    correct_cfg = task.get_correct_config(lang)

    mc_options = []
    if task.task_type == BaseTask.TASK_MULTIPLE_CHOICE:
        for opt in options_cfg.get('choices', []):
            text = _pick_localized_mapping_value(opt, 'text', lang)
            mc_options.append({'id': opt['id'], 'text': text})

    blanks_count = 0
    if task.task_type == BaseTask.TASK_FILL_BLANK:
        blanks_cfg = correct_cfg.get('blanks')
        if blanks_cfg:
            blanks_count = len(blanks_cfg)

    output_lines_count = 1
    if task.task_type == BaseTask.TASK_OUTPUT_PREDICT:
        accepted_list = correct_cfg.get('accepted', [])
        if isinstance(accepted_list, str):
            accepted_list = [accepted_list]
        if accepted_list:
            output_lines_count = max(
                len(str(item).replace('\r\n', '\n').replace('\r', '\n').strip().split('\n'))
                for item in accepted_list
            )

    client_test_config = None
    if task.task_type == BaseTask.TASK_CODE:
        expected_outputs = correct_cfg.get('expected_outputs')
        test_cases = correct_cfg.get('test_cases')
        client_test_config = {
            'expected_output': correct_cfg.get('expected_output'),
            'expected_outputs': expected_outputs if isinstance(expected_outputs, list) else None,
            'test_cases': test_cases if isinstance(test_cases, list) else None,
            'case_sensitive': correct_cfg.get('case_sensitive', True),
            'test_code': correct_cfg.get('test_code', ''),
            'strip_output': correct_cfg.get('strip_output', True),
            'mock_inputs': correct_cfg.get('mock_inputs', []),
        }

    submitted_answer = progress_obj.submitted_answer if progress_obj else {}
    starter_code = task.get_starter_code(lang)
    if (
        submitted_answer
        and 'code' in submitted_answer
        and (submitted_answer.get('lang') == lang or not starter_code)
    ):
        initial_code = submitted_answer.get('code', starter_code)
    else:
        initial_code = starter_code

    type_labels = {
        BaseTask.TASK_MULTIPLE_CHOICE: t['task_type_multiple_choice'],
        BaseTask.TASK_OUTPUT_PREDICT: t['task_type_output_predict'],
        BaseTask.TASK_FILL_BLANK: t['task_type_fill_blank'],
        BaseTask.TASK_CODE: t['task_type_code'],
    }

    return {
        'obj': task,
        'id': task.id,
        'number': task.number,
        'task_type': task.task_type,
        'type_label': type_labels.get(task.task_type, task.task_type),
        'prompt': task.get_localized('prompt', lang),
        'hint': task.get_localized('hint', lang),
        'explanation': task.get_localized('explanation', lang),
        'code_snippet': task.get_code_snippet(lang),
        'mc_options': mc_options,
        'blanks_count': blanks_count,
        'output_is_multiline': output_lines_count > 1,
        'output_rows': max(2, min(output_lines_count + 1, 8)),
        'starter_code': starter_code,
        'initial_code': initial_code,
        'submitted_answer': submitted_answer or {},
        'is_completed': bool(progress_obj and progress_obj.is_completed),
        'client_test_config': client_test_config,
    }


@login_required
@require_GET
def dashboard_view(request):
    """Display all topics with localized numbers, titles, and lock statuses."""
    lang = getattr(request, 'lang', DEFAULT_LANGUAGE)
    topics_data = get_dashboard_topics(request.user)
    latest_request = request.user.access_requests.first()
    return render(
        request,
        'courses/dashboard.html',
        {
            'topics_data': topics_data,
            'has_any_access': request.user.has_any_access(),
            'access_summary': request.user.get_access_summary(lang),
            'latest_access_request': latest_request,
        },
    )


def _build_topic_roadmap(user, topic: Topic, snap) -> dict:
    """Return stages and homework progress/access metadata for the topic roadmap strip."""
    stages_data = []
    for st in topic.stages.prefetch_related('tasks').order_by('number'):
        stages_data.append({
            'stage': st,
            'access': get_stage_access(user, st, snapshot=snap),
            'progress': get_stage_progress(user, st, snapshot=snap),
        })
    return {
        'roadmap_stages': stages_data,
        'roadmap_hw_access': get_homework_access(user, topic, snapshot=snap),
        'roadmap_hw_progress': get_homework_progress(user, topic, snapshot=snap),
    }


@login_required
@require_GET
def topic_detail_view(request, topic_number: int):
    """Show stages and homework for a Topic, enforcing the Double Lock."""
    lang = getattr(request, 'lang', DEFAULT_LANGUAGE)
    topic = get_object_or_404(Topic, number=topic_number, is_published=True)
    snap = get_user_snapshot(request.user)
    access = get_topic_access(request.user, topic, snapshot=snap)
    if not access['can_access']:
        return render(
            request,
            'courses/locked.html',
            {
                'topic': topic,
                'lock_message': _format_lock_reason(access, lang),
                'access_info': access,
                'latest_access_request': request.user.access_requests.first(),
            },
            status=403,
        )

    topic_progress = get_topic_progress(request.user, topic, snapshot=snap)
    roadmap = _build_topic_roadmap(request.user, topic, snap)

    return render(
        request,
        'courses/topic_detail.html',
        {
            'topic': topic,
            'topic_progress': topic_progress,
            'stages_data': roadmap['roadmap_stages'],
            'hw_access': roadmap['roadmap_hw_access'],
            'hw_progress': roadmap['roadmap_hw_progress'],
            **roadmap,
        },
    )


@login_required
@require_GET
def stage_detail_view(request, topic_number: int, stage_number: int):
    """Display stage theory, code examples, and its 10 tasks if unlocked."""
    lang = getattr(request, 'lang', DEFAULT_LANGUAGE)
    topic = get_object_or_404(Topic, number=topic_number, is_published=True)
    stage = get_object_or_404(Stage, topic=topic, number=stage_number)
    snap = get_user_snapshot(request.user)

    access = get_stage_access(request.user, stage, snapshot=snap)
    if not access['can_access']:
        return render(
            request,
            'courses/locked.html',
            {
                'topic': topic,
                'stage': stage,
                'lock_message': _format_lock_reason(access, lang),
                'access_info': access,
                'latest_access_request': request.user.access_requests.first(),
            },
            status=403,
        )

    stage_progress = get_stage_progress(request.user, stage, snapshot=snap)
    topic_progress = get_topic_progress(request.user, topic, snapshot=snap)

    tasks = list(stage.tasks.order_by('number'))
    progress_map = {
        p.task_id: p
        for p in UserStageTaskProgress.objects.filter(user=request.user, task__in=tasks)
    }
    serialized_tasks = [
        _serialize_task_for_template(task, progress_map.get(task.id), lang)
        for task in tasks
    ]

    localized_examples = []
    for example in stage.code_examples or []:
        localized_examples.append({
            'title': _pick_localized_mapping_value(example, 'title', lang),
            'code': _pick_localized_mapping_value(example, 'code', lang),
            'output': _pick_localized_mapping_value(example, 'output', lang),
        })

    next_stage = Stage.objects.filter(topic=topic, number__gt=stage.number).order_by('number').first()
    if next_stage:
        next_url = reverse('courses:stage_detail', args=[topic.number, next_stage.number])
        next_label_key = 'next_stage_btn'
    else:
        next_url = reverse('courses:homework_detail', args=[topic.number])
        next_label_key = 'go_to_homework_btn'

    roadmap = _build_topic_roadmap(request.user, topic, snap)
    return render(
        request,
        'courses/stage_detail.html',
        {
            'topic': topic,
            'stage': stage,
            'stage_progress': stage_progress,
            'topic_progress': topic_progress,
            'tasks_data': serialized_tasks,
            'code_examples': localized_examples,
            'next_url': next_url,
            'next_label_key': next_label_key,
            'next_stage': next_stage,
            **roadmap,
        },
    )


@login_required
@require_GET
def homework_detail_view(request, topic_number: int):
    """Display final homework tasks for a Topic once all stages are completed."""
    lang = getattr(request, 'lang', DEFAULT_LANGUAGE)
    topic = get_object_or_404(Topic, number=topic_number, is_published=True)
    snap = get_user_snapshot(request.user)

    access = get_homework_access(request.user, topic, snapshot=snap)
    if not access['can_access']:
        return render(
            request,
            'courses/locked.html',
            {
                'topic': topic,
                'lock_message': _format_lock_reason(access, lang),
                'access_info': access,
                'latest_access_request': request.user.access_requests.first(),
            },
            status=403,
        )

    hw_progress = get_homework_progress(request.user, topic, snapshot=snap)
    topic_progress = get_topic_progress(request.user, topic, snapshot=snap)

    tasks = list(topic.homework_tasks.order_by('number'))
    progress_map = {
        p.task_id: p
        for p in UserHomeworkTaskProgress.objects.filter(user=request.user, task__in=tasks)
    }
    serialized_tasks = [
        _serialize_task_for_template(task, progress_map.get(task.id), lang)
        for task in tasks
    ]

    next_topic = Topic.objects.filter(is_published=True, number__gt=topic.number).order_by('number').first()
    next_topic_url = None
    if next_topic and request.user.has_admin_access_to_topic(next_topic.number):
        next_topic_url = reverse('courses:topic_detail', args=[next_topic.number])

    roadmap = _build_topic_roadmap(request.user, topic, snap)
    return render(
        request,
        'courses/homework_detail.html',
        {
            'topic': topic,
            'hw_progress': hw_progress,
            'topic_progress': topic_progress,
            'tasks_data': serialized_tasks,
            'homework_intro': topic.get_localized('homework_intro', lang),
            'next_topic': next_topic,
            'next_topic_url': next_topic_url,
            **roadmap,
        },
    )


def _parse_json_body(request) -> dict:
    try:
        data = json.loads(request.body.decode('utf-8') or '{}')
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}


@login_required
@require_POST
def submit_stage_task_view(request, task_id: int):
    """Validate and record a StageTask submission via JSON API."""
    lang = getattr(request, 'lang', DEFAULT_LANGUAGE)
    t = get_translations(lang)
    task = get_object_or_404(StageTask.objects.select_related('stage__topic'), id=task_id)
    stage = task.stage
    topic = stage.topic

    snap_before = get_user_snapshot(request.user)
    access = get_stage_access(request.user, stage, snapshot=snap_before)
    if not access['can_access']:
        return JsonResponse(
            {'ok': False, 'is_correct': False, 'message': _format_lock_reason(access, lang)},
            status=403,
        )

    was_stage_completed = get_stage_progress(request.user, stage, snapshot=snap_before)['is_completed']
    payload = _parse_json_body(request)
    evaluation = evaluate_task_submission(task, payload, lang=lang)

    progress_obj, _ = UserStageTaskProgress.objects.get_or_create(user=request.user, task=task)
    progress_obj.attempts += 1
    stored_answer = {}
    if task.task_type == BaseTask.TASK_CODE:
        stored_answer = {'code': str(payload.get('code', '')), 'lang': lang}
    elif task.task_type == BaseTask.TASK_FILL_BLANK and 'blanks' in payload:
        stored_answer = {'blanks': payload.get('blanks', [])}
    else:
        stored_answer = {'answer': str(payload.get('answer', ''))}
    progress_obj.submitted_answer = stored_answer

    if evaluation['is_correct']:
        progress_obj.is_completed = True
        if progress_obj.completed_at is None:
            progress_obj.completed_at = timezone.now()
    else:
        progress_obj.wrong_attempts += 1
        progress_obj.last_error = str(evaluation.get('message') or '')[:500]
        progress_obj.last_error_at = timezone.now()
    progress_obj.save()

    snap_after = get_user_snapshot(request.user)
    stage_progress = get_stage_progress(request.user, stage, snapshot=snap_after)
    topic_progress = get_topic_progress(request.user, topic, snapshot=snap_after)
    course_progress = get_course_progress(request.user, snapshot=snap_after)

    stage_completed_now = (not was_stage_completed) and stage_progress['is_completed']
    celebration_message = ''
    next_url = ''
    next_label = ''
    if stage_progress['is_completed']:
        next_stage = Stage.objects.filter(topic=topic, number__gt=stage.number).order_by('number').first()
        if next_stage:
            next_url = reverse('courses:stage_detail', args=[topic.number, next_stage.number])
            next_label = t['next_stage_btn']
        else:
            next_url = reverse('courses:homework_detail', args=[topic.number])
            next_label = t['go_to_homework_btn']
    if stage_completed_now:
        celebration_message = pick_stage_celebration(request.user.first_name, lang)

    return JsonResponse({
        'ok': True,
        'is_correct': evaluation['is_correct'],
        'message': evaluation['message'],
        'explanation': task.get_localized('explanation', lang) if evaluation['is_correct'] else '',
        'stage_progress': stage_progress,
        'topic_progress': topic_progress,
        'course_progress': course_progress,
        'stage_completed_now': stage_completed_now,
        'celebration_title': t['celebration_stage_title'] if stage_completed_now else '',
        'celebration_message': celebration_message,
        'next_url': next_url,
        'next_label': next_label,
    })


@login_required
@require_POST
def submit_homework_task_view(request, task_id: int):
    """Validate and record a HomeworkTask submission via JSON API."""
    lang = getattr(request, 'lang', DEFAULT_LANGUAGE)
    t = get_translations(lang)
    task = get_object_or_404(HomeworkTask.objects.select_related('topic'), id=task_id)
    topic = task.topic

    snap_before = get_user_snapshot(request.user)
    access = get_homework_access(request.user, topic, snapshot=snap_before)
    if not access['can_access']:
        return JsonResponse(
            {'ok': False, 'is_correct': False, 'message': _format_lock_reason(access, lang)},
            status=403,
        )

    was_topic_completed = get_topic_progress(request.user, topic, snapshot=snap_before)['is_completed']
    payload = _parse_json_body(request)
    evaluation = evaluate_task_submission(task, payload, lang=lang)

    progress_obj, _ = UserHomeworkTaskProgress.objects.get_or_create(user=request.user, task=task)
    progress_obj.attempts += 1
    if task.task_type == BaseTask.TASK_CODE:
        progress_obj.submitted_answer = {'code': str(payload.get('code', '')), 'lang': lang}
    elif task.task_type == BaseTask.TASK_FILL_BLANK and 'blanks' in payload:
        progress_obj.submitted_answer = {'blanks': payload.get('blanks', [])}
    else:
        progress_obj.submitted_answer = {'answer': str(payload.get('answer', ''))}

    if evaluation['is_correct']:
        progress_obj.is_completed = True
        if progress_obj.completed_at is None:
            progress_obj.completed_at = timezone.now()
    else:
        progress_obj.wrong_attempts += 1
        progress_obj.last_error = str(evaluation.get('message') or '')[:500]
        progress_obj.last_error_at = timezone.now()
    progress_obj.save()

    snap_after = get_user_snapshot(request.user)
    homework_progress = get_homework_progress(request.user, topic, snapshot=snap_after)
    topic_progress = get_topic_progress(request.user, topic, snapshot=snap_after)
    course_progress = get_course_progress(request.user, snapshot=snap_after)

    topic_completed_now = (not was_topic_completed) and topic_progress['is_completed']
    celebration_message = ''
    next_url = reverse('courses:dashboard')
    next_label = t['back_to_course_btn']
    next_topic_notice = ''

    next_topic = Topic.objects.filter(is_published=True, number__gt=topic.number).order_by('number').first()
    if topic_progress['is_completed']:
        if next_topic and request.user.has_admin_access_to_topic(next_topic.number):
            next_url = reverse('courses:topic_detail', args=[next_topic.number])
            next_label = t['next_topic_btn']
        elif next_topic:
            next_topic_notice = t['next_topic_needs_admin']

    if topic_completed_now:
        celebration_message = format_topic_celebration(
            request.user.first_name,
            topic.get_display_title(lang),
            lang,
        )

    return JsonResponse({
        'ok': True,
        'is_correct': evaluation['is_correct'],
        'message': evaluation['message'],
        'explanation': task.get_localized('explanation', lang) if evaluation['is_correct'] else '',
        'homework_progress': homework_progress,
        'topic_progress': topic_progress,
        'course_progress': course_progress,
        'topic_completed_now': topic_completed_now,
        'celebration_title': t['celebration_topic_title'] if topic_completed_now else '',
        'celebration_message': celebration_message,
        'next_url': next_url,
        'next_label': next_label,
        'next_topic_notice': next_topic_notice,
    })
