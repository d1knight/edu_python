"""Bulk analytics and monitoring helpers for the Django Jazzmin Admin Dashboard."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from django.contrib.auth import get_user_model
from django.urls import reverse

from courses.models import (
    BaseTask,
    Topic,
    UserHomeworkTaskProgress,
    UserStageTaskProgress,
)

User = get_user_model()

TASK_TYPE_LABELS = dict(BaseTask.TASK_TYPES)


def _format_answer_preview(submitted_answer: dict | None, max_len: int = 120) -> str:
    """Format a student's stored JSON submission into a readable preview."""
    if not isinstance(submitted_answer, dict) or not submitted_answer:
        return '—'
    if 'code' in submitted_answer:
        raw = str(submitted_answer.get('code') or '').strip()
    elif 'blanks' in submitted_answer:
        blanks = submitted_answer.get('blanks') or []
        if isinstance(blanks, list):
            raw = ' | '.join(str(item) for item in blanks)
        else:
            raw = str(blanks)
    else:
        raw = str(submitted_answer.get('answer') or '').strip()

    if not raw:
        return '—'
    compact = ' '.join(raw.splitlines())
    if len(compact) > max_len:
        return compact[: max_len - 1] + '…'
    return compact


def _truncate(text: str, max_len: int = 95) -> str:
    clean = ' '.join((text or '').split())
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1] + '…'


def _classify_difficulty(
    total_attempts: int,
    error_rate: int,
    completion_rate: int | None = None,
) -> tuple[str, str, str]:
    """Return (level_key, russian_label, css_class) for a topic or stage."""
    if total_attempts == 0:
        return ('none', 'Нет данных', 'is-none')
    if error_rate >= 45 or (
        completion_rate is not None and error_rate >= 30 and completion_rate < 40
    ):
        return ('hard', 'Сложная', 'is-hard')
    if error_rate >= 20:
        return ('medium', 'Средняя', 'is-medium')
    return ('easy', 'Лёгкая', 'is-easy')


def _get_user_allowed_topic_numbers(
    user,
    topic_id_to_number: dict[int, int],
    all_topic_numbers: list[int],
    explicit_topic_ids: set[int],
) -> set[int]:
    """Compute accessible topic numbers for a user in memory with zero extra queries."""
    if user.has_full_access:
        return set(all_topic_numbers)

    allowed = {
        topic_id_to_number[tid]
        for tid in explicit_topic_ids
        if tid in topic_id_to_number
    }

    if user.access_from_topic is not None or user.access_to_topic is not None:
        start = user.access_from_topic or 1
        end = user.access_to_topic
        for num in all_topic_numbers:
            if end is None:
                if num >= start:
                    allowed.add(num)
            elif start <= num <= end:
                allowed.add(num)

    return allowed


def _summarize_access_label(
    user,
    allowed_numbers: set[int],
    total_topics: int,
) -> str:
    if user.has_full_access:
        return f'Полный ({total_topics}/{total_topics})'
    if not allowed_numbers:
        return 'Нет доступа'
    nums = sorted(allowed_numbers)
    if len(nums) == 1:
        return f'Тема №{nums[0]}'
    if nums == list(range(nums[0], nums[-1] + 1)):
        return f'Темы {nums[0]}–{nums[-1]}'
    if len(nums) <= 4:
        return 'Темы ' + ', '.join(str(n) for n in nums)
    return f'{len(nums)}/{total_topics} тем'


def _effective_wrong_count(row) -> int:
    """Return wrong attempts, falling back safely if a row pre-dates explicit tracking."""
    if row.wrong_attempts:
        return int(row.wrong_attempts)
    if row.is_completed:
        return max(int(row.attempts) - 1, 0)
    return int(row.attempts)


def _error_timestamp(row) -> datetime | None:
    return row.last_error_at or row.updated_at


def _build_student_current_location(
    user_completed_stage_ids: set[int],
    user_completed_hw_ids: set[int],
    topics: list[Topic],
    allowed_numbers: set[int],
) -> tuple[int, str]:
    """Return (completed_topics_count, human_readable_current_location) for a student."""
    completed_topics = 0
    first_incomplete_label = ''

    for topic in topics:
        stages = list(topic.stages.all())
        hw_tasks = list(topic.homework_tasks.all())

        completed_stages = 0
        next_stage_num = None
        for stage in stages:
            task_ids = [t.id for t in stage.tasks.all()]
            if task_ids and all(tid in user_completed_stage_ids for tid in task_ids):
                completed_stages += 1
            elif next_stage_num is None:
                next_stage_num = stage.number

        hw_ids = [h.id for h in hw_tasks]
        hw_done = len(hw_ids) > 0 and all(hid in user_completed_hw_ids for hid in hw_ids)
        topic_done = len(stages) > 0 and completed_stages == len(stages) and hw_done

        if topic_done:
            completed_topics += 1
        elif not first_incomplete_label and topic.number in allowed_numbers:
            if next_stage_num is not None:
                first_incomplete_label = f'Тема №{topic.number} · Этап {next_stage_num}'
            else:
                first_incomplete_label = f'Тема №{topic.number} · ДЗ'

    if completed_topics == len(topics) and topics:
        return completed_topics, 'Курс завершён'
    if first_incomplete_label:
        return completed_topics, first_incomplete_label
    if not allowed_numbers:
        return completed_topics, 'Ожидает доступ'
    return completed_topics, 'Не приступал'


def build_monitoring_dashboard_data(
    topic_number: int | None = None,
    include_staff: bool = False,
) -> dict:
    """Aggregate course progress, mistake counts, topic difficulty, Top & Anti-Top students."""
    topics = list(
        Topic.objects.filter(is_published=True)
        .prefetch_related('stages__tasks', 'homework_tasks')
        .order_by('number')
    )
    topic_id_to_number = {t.id: t.number for t in topics}
    all_topic_numbers = [t.number for t in topics]

    users_qs = User.objects.all() if include_staff else User.objects.filter(
        is_staff=False,
        is_superuser=False,
    )
    users = list(users_qs.order_by('-date_joined'))
    user_ids = [u.id for u in users]

    explicit_topics_by_user: dict[int, set[int]] = defaultdict(set)
    if user_ids:
        for uid, tid in User.allowed_topics.through.objects.filter(
            user_id__in=user_ids
        ).values_list('user_id', 'topic_id'):
            explicit_topics_by_user[uid].add(tid)

    stage_rows = list(
        UserStageTaskProgress.objects.filter(
            user_id__in=user_ids,
            task__stage__topic__is_published=True,
        ).select_related('user', 'task', 'task__stage', 'task__stage__topic')
    ) if user_ids else []

    hw_rows = list(
        UserHomeworkTaskProgress.objects.filter(
            user_id__in=user_ids,
            task__topic__is_published=True,
        ).select_related('user', 'task', 'task__topic')
    ) if user_ids else []

    # Pre-index progress per user, topic, stage, and task in one linear pass
    user_stage_rows: dict[int, list[UserStageTaskProgress]] = defaultdict(list)
    user_hw_rows: dict[int, list[UserHomeworkTaskProgress]] = defaultdict(list)
    user_completed_stage_ids: dict[int, set[int]] = defaultdict(set)
    user_completed_hw_ids: dict[int, set[int]] = defaultdict(set)

    topic_stage_rows: dict[int, list[UserStageTaskProgress]] = defaultdict(list)
    topic_hw_rows: dict[int, list[UserHomeworkTaskProgress]] = defaultdict(list)
    stage_rows_by_stage: dict[int, list[UserStageTaskProgress]] = defaultdict(list)
    stage_task_rows_map: dict[int, list[UserStageTaskProgress]] = defaultdict(list)
    hw_task_rows_map: dict[int, list[UserHomeworkTaskProgress]] = defaultdict(list)

    for row in stage_rows:
        user_stage_rows[row.user_id].append(row)
        if row.is_completed:
            user_completed_stage_ids[row.user_id].add(row.task_id)
        topic_id = row.task.stage.topic_id
        topic_stage_rows[topic_id].append(row)
        stage_rows_by_stage[row.task.stage_id].append(row)
        stage_task_rows_map[row.task_id].append(row)

    for row in hw_rows:
        user_hw_rows[row.user_id].append(row)
        if row.is_completed:
            user_completed_hw_ids[row.user_id].add(row.task_id)
        topic_hw_rows[row.task.topic_id].append(row)
        hw_task_rows_map[row.task_id].append(row)

    total_tasks_in_course = 0
    topics_analysis: list[dict] = []
    hardest_stages: list[dict] = []

    for topic in topics:
        stages = sorted(topic.stages.all(), key=lambda s: s.number)
        hw_tasks = sorted(topic.homework_tasks.all(), key=lambda h: h.number)
        topic_task_count = sum(len(st.tasks.all()) for st in stages) + len(hw_tasks)
        total_tasks_in_course += topic_task_count

        t_stage_rows = topic_stage_rows[topic.id]
        t_hw_rows = topic_hw_rows[topic.id]
        t_all_rows = [*t_stage_rows, *t_hw_rows]

        started_user_ids = {r.user_id for r in t_all_rows if r.attempts > 0}
        completed_by_user = 0
        for uid in started_user_ids:
            uid_stage_ok = all(
                all(t.id in user_completed_stage_ids[uid] for t in st.tasks.all())
                for st in stages
                if st.tasks.all()
            )
            uid_hw_ok = bool(hw_tasks) and all(
                h.id in user_completed_hw_ids[uid] for h in hw_tasks
            )
            if stages and uid_stage_ok and uid_hw_ok:
                completed_by_user += 1

        t_completed_tasks = sum(1 for r in t_all_rows if r.is_completed)
        t_attempts = sum(r.attempts for r in t_all_rows)
        t_wrong = sum(_effective_wrong_count(r) for r in t_all_rows)
        t_error_rate = int(round((t_wrong / t_attempts) * 100)) if t_attempts > 0 else 0

        students_started_count = len(started_user_ids)
        completion_rate = (
            int(round((completed_by_user / students_started_count) * 100))
            if students_started_count > 0
            else 0
        )
        avg_task_completion = (
            int(
                round(
                    (t_completed_tasks / (students_started_count * topic_task_count)) * 100
                )
            )
            if students_started_count > 0 and topic_task_count > 0
            else 0
        )
        avg_wrong_per_student = (
            round(t_wrong / students_started_count, 1)
            if students_started_count > 0
            else 0.0
        )

        diff_level, diff_label, diff_css = _classify_difficulty(
            t_attempts,
            t_error_rate,
            completion_rate if students_started_count > 0 else None,
        )
        difficulty_score = (
            t_error_rate + max(0, 100 - avg_task_completion) * 0.35
            if t_attempts > 0
            else -1.0
        )

        # Stage-by-stage breakdown + Homework row for this topic
        stages_breakdown: list[dict] = []
        for stage in stages:
            st_tasks = sorted(stage.tasks.all(), key=lambda t: t.number)
            s_rows = stage_rows_by_stage[stage.id]
            s_started = {r.user_id for r in s_rows if r.attempts > 0}
            s_completed_users = sum(
                1
                for uid in s_started
                if st_tasks
                and all(t.id in user_completed_stage_ids[uid] for t in st_tasks)
            )
            s_completed_tasks = sum(1 for r in s_rows if r.is_completed)
            s_attempts = sum(r.attempts for r in s_rows)
            s_wrong = sum(_effective_wrong_count(r) for r in s_rows)
            s_error_rate = int(round((s_wrong / s_attempts) * 100)) if s_attempts > 0 else 0
            s_completion_rate = (
                int(round((s_completed_users / len(s_started)) * 100))
                if s_started
                else 0
            )
            s_level, s_label, s_css = _classify_difficulty(
                s_attempts,
                s_error_rate,
                s_completion_rate if s_started else None,
            )
            stage_entry = {
                'kind': 'stage',
                'topic': topic,
                'number': stage.number,
                'label': f'Этап {stage.number}: {stage.title_ru}',
                'tasks_count': len(st_tasks),
                'students_started': len(s_started),
                'students_completed': s_completed_users,
                'completion_rate': s_completion_rate,
                'completed_tasks': s_completed_tasks,
                'total_attempts': s_attempts,
                'total_wrong': s_wrong,
                'error_rate': s_error_rate,
                'difficulty_level': s_level,
                'difficulty_label': s_label,
                'difficulty_css': s_css,
                'admin_url': reverse('admin:courses_stage_change', args=[stage.id]),
            }
            stages_breakdown.append(stage_entry)
            if s_wrong > 0 and (topic_number is None or topic.number == topic_number):
                hardest_stages.append(stage_entry)

        hw_started = {r.user_id for r in t_hw_rows if r.attempts > 0}
        hw_completed_users = sum(
            1
            for uid in hw_started
            if hw_tasks and all(h.id in user_completed_hw_ids[uid] for h in hw_tasks)
        )
        hw_completed_tasks = sum(1 for r in t_hw_rows if r.is_completed)
        hw_attempts = sum(r.attempts for r in t_hw_rows)
        hw_wrong = sum(_effective_wrong_count(r) for r in t_hw_rows)
        hw_error_rate = int(round((hw_wrong / hw_attempts) * 100)) if hw_attempts > 0 else 0
        hw_completion_rate = (
            int(round((hw_completed_users / len(hw_started)) * 100))
            if hw_started
            else 0
        )
        hw_level, hw_label, hw_css = _classify_difficulty(
            hw_attempts,
            hw_error_rate,
            hw_completion_rate if hw_started else None,
        )
        hw_entry = {
            'kind': 'homework',
            'topic': topic,
            'number': 999,
            'label': 'Домашнее задание',
            'tasks_count': len(hw_tasks),
            'students_started': len(hw_started),
            'students_completed': hw_completed_users,
            'completion_rate': hw_completion_rate,
            'completed_tasks': hw_completed_tasks,
            'total_attempts': hw_attempts,
            'total_wrong': hw_wrong,
            'error_rate': hw_error_rate,
            'difficulty_level': hw_level,
            'difficulty_label': hw_label,
            'difficulty_css': hw_css,
            'admin_url': reverse('admin:courses_topic_change', args=[topic.id]),
        }
        stages_breakdown.append(hw_entry)
        if hw_wrong > 0 and (topic_number is None or topic.number == topic_number):
            hardest_stages.append(hw_entry)

        topics_analysis.append({
            'topic': topic,
            'stages_count': len(stages),
            'homework_count': len(hw_tasks),
            'total_tasks': topic_task_count,
            'students_started': students_started_count,
            'students_completed': completed_by_user,
            'completion_rate': completion_rate,
            'avg_task_completion': avg_task_completion,
            'total_completed_tasks': t_completed_tasks,
            'total_attempts': t_attempts,
            'total_wrong': t_wrong,
            'avg_wrong_per_student': avg_wrong_per_student,
            'error_rate': t_error_rate,
            'difficulty_level': diff_level,
            'difficulty_label': diff_label,
            'difficulty_css': diff_css,
            'difficulty_score': difficulty_score,
            'stages_breakdown': stages_breakdown,
        })

    selected_topic_data = None
    if topic_number is not None:
        for entry in topics_analysis:
            if entry['topic'].number == topic_number:
                selected_topic_data = entry
                break

    hardest_stages.sort(
        key=lambda item: (-item['error_rate'], -item['total_wrong'], item['completion_rate'])
    )

    topics_with_activity = [t for t in topics_analysis if t['total_attempts'] > 0]
    hardest_topic = (
        max(topics_with_activity, key=lambda t: (t['difficulty_score'], t['total_wrong']))
        if topics_with_activity
        else None
    )
    easiest_topic = None
    if len(topics_with_activity) >= 2:
        easiest_topic = min(
            topics_with_activity,
            key=lambda t: (t['error_rate'], -t['avg_task_completion'], t['total_wrong']),
        )
        if hardest_topic and easiest_topic['topic'].id == hardest_topic['topic'].id:
            easiest_topic = None
    elif len(topics_with_activity) == 1 and topics_with_activity[0]['difficulty_level'] == 'easy':
        easiest_topic = topics_with_activity[0]

    # Most problematic individual tasks
    problematic_tasks: list[dict] = []
    for topic in topics:
        if topic_number is not None and topic.number != topic_number:
            continue
        for stage in sorted(topic.stages.all(), key=lambda s: s.number):
            for task in sorted(stage.tasks.all(), key=lambda t: t.number):
                rows = stage_task_rows_map[task.id]
                if not rows:
                    continue
                total_wrong = sum(_effective_wrong_count(r) for r in rows)
                if total_wrong <= 0:
                    continue
                total_attempts = sum(r.attempts for r in rows)
                affected = sum(1 for r in rows if _effective_wrong_count(r) > 0)
                solved = sum(1 for r in rows if r.is_completed)
                stuck = sum(1 for r in rows if not r.is_completed and r.attempts > 0)
                error_rate = int(round((total_wrong / total_attempts) * 100)) if total_attempts > 0 else 0
                problematic_tasks.append({
                    'kind': 'stage',
                    'topic_number': topic.number,
                    'location_label': f'Тема №{topic.number} → Этап {stage.number} → Задание №{task.number}',
                    'stage_label': f'Этап {stage.number}: {stage.title_ru}',
                    'task_type_label': TASK_TYPE_LABELS.get(task.task_type, task.task_type),
                    'prompt_short': _truncate(task.prompt_ru, 100),
                    'total_wrong': total_wrong,
                    'total_attempts': total_attempts,
                    'affected_students': affected,
                    'solved_students': solved,
                    'stuck_students': stuck,
                    'error_rate': error_rate,
                    'admin_edit_url': reverse('admin:courses_stagetask_change', args=[task.id]),
                })

        for hw in sorted(topic.homework_tasks.all(), key=lambda h: h.number):
            rows = hw_task_rows_map[hw.id]
            if not rows:
                continue
            total_wrong = sum(_effective_wrong_count(r) for r in rows)
            if total_wrong <= 0:
                continue
            total_attempts = sum(r.attempts for r in rows)
            affected = sum(1 for r in rows if _effective_wrong_count(r) > 0)
            solved = sum(1 for r in rows if r.is_completed)
            stuck = sum(1 for r in rows if not r.is_completed and r.attempts > 0)
            error_rate = int(round((total_wrong / total_attempts) * 100)) if total_attempts > 0 else 0
            problematic_tasks.append({
                'kind': 'homework',
                'topic_number': topic.number,
                'location_label': f'Тема №{topic.number} → ДЗ №{hw.number}',
                'stage_label': 'Домашнее задание',
                'task_type_label': TASK_TYPE_LABELS.get(hw.task_type, hw.task_type),
                'prompt_short': _truncate(hw.prompt_ru, 100),
                'total_wrong': total_wrong,
                'total_attempts': total_attempts,
                'affected_students': affected,
                'solved_students': solved,
                'stuck_students': stuck,
                'error_rate': error_rate,
                'admin_edit_url': reverse('admin:courses_homeworktask_change', args=[hw.id]),
            })

    problematic_tasks.sort(
        key=lambda item: (
            -item['total_wrong'],
            -item['affected_students'],
            -item['error_rate'],
            item['topic_number'],
        )
    )

    # Per-student ranking & Anti-Top analytics
    all_students: list[dict] = []
    students_with_access = 0
    active_students = 0
    total_completed_tasks = 0
    total_attempts_all = 0
    total_wrong_all = 0

    for user in users:
        allowed_numbers = _get_user_allowed_topic_numbers(
            user,
            topic_id_to_number,
            all_topic_numbers,
            explicit_topics_by_user[user.id],
        )
        has_access = bool(allowed_numbers)
        if has_access:
            students_with_access += 1

        u_stage_rows = user_stage_rows[user.id]
        u_hw_rows = user_hw_rows[user.id]
        u_all_rows = [*u_stage_rows, *u_hw_rows]

        # Filtered rows for overall course vs topic filter
        if topic_number is not None:
            filtered_rows = [
                *[r for r in u_stage_rows if r.task.stage.topic.number == topic_number],
                *[r for r in u_hw_rows if r.task.topic.number == topic_number],
            ]
        else:
            filtered_rows = u_all_rows

        u_completed_tasks = sum(1 for r in u_all_rows if r.is_completed)
        u_attempts = sum(r.attempts for r in filtered_rows)
        u_wrong = sum(_effective_wrong_count(r) for r in filtered_rows)
        u_stuck = sum(1 for r in filtered_rows if r.attempts > 0 and not r.is_completed)

        if any(r.attempts > 0 for r in u_all_rows):
            active_students += 1

        total_completed_tasks += sum(1 for r in filtered_rows if r.is_completed)
        total_attempts_all += u_attempts
        total_wrong_all += u_wrong

        if u_attempts > 0:
            error_rate = int(round((u_wrong / u_attempts) * 100))
            accuracy = max(0, 100 - error_rate)
        else:
            error_rate = 0
            accuracy = None

        completed_topics, current_location = _build_student_current_location(
            user_completed_stage_ids[user.id],
            user_completed_hw_ids[user.id],
            topics,
            allowed_numbers,
        )

        # Which topic has the most errors for this student
        errors_by_topic: dict[int, int] = defaultdict(int)
        for r in u_stage_rows:
            errors_by_topic[r.task.stage.topic.number] += _effective_wrong_count(r)
        for r in u_hw_rows:
            errors_by_topic[r.task.topic.number] += _effective_wrong_count(r)
        most_error_topic = None
        if errors_by_topic:
            top_err_num, top_err_cnt = max(errors_by_topic.items(), key=lambda pair: pair[1])
            if top_err_cnt > 0:
                most_error_topic = f'Тема №{top_err_num} ({top_err_cnt})'

        timestamps = [r.updated_at for r in u_all_rows if r.updated_at is not None]
        last_activity = max(timestamps) if timestamps else None

        task_progress_percent = (
            int(round((u_completed_tasks / total_tasks_in_course) * 100))
            if total_tasks_in_course > 0
            else 0
        )

        # Compute Anti-Top risk score
        risk_score = 0.0
        risk_reason = ''
        if u_wrong > 0 or u_stuck > 0:
            risk_score = u_wrong * 2.5 + u_stuck * 4.0 + error_rate * 0.6 - u_completed_tasks * 0.15
            if u_stuck > 0 and u_wrong > 0:
                risk_reason = f'{u_wrong} ош. · не решено: {u_stuck}'
            elif u_wrong > 0:
                risk_reason = f'{u_wrong} ош. ({error_rate}%)'
            else:
                risk_reason = f'Не завершено: {u_stuck}'
        elif has_access and u_completed_tasks == 0:
            risk_score = 15.0
            risk_reason = 'Есть доступ, 0 заданий'
        elif has_access and task_progress_percent < 100:
            risk_score = max(1.0, (100 - task_progress_percent) * 0.1)
            risk_reason = f'Прогресс {task_progress_percent}%'

        all_students.append({
            'user': user,
            'full_name': user.get_full_name(),
            'phone': user.phone,
            'initials': user.get_initials(),
            'avatar_color': user.get_avatar_color(),
            'has_access': has_access,
            'access_label': _summarize_access_label(user, allowed_numbers, len(topics)),
            'completed_topics': completed_topics,
            'total_topics': len(topics),
            'completed_tasks': u_completed_tasks,
            'total_tasks': total_tasks_in_course,
            'task_progress_percent': task_progress_percent,
            'total_attempts': u_attempts,
            'total_wrong': u_wrong,
            'stuck_tasks': u_stuck,
            'accuracy': accuracy,
            'error_rate': error_rate,
            'current_location': current_location,
            'most_error_topic': most_error_topic or '—',
            'last_activity': last_activity,
            'risk_score': risk_score,
            'risk_reason': risk_reason or 'Без замечаний',
            'detail_url': reverse('admin_monitoring_student', args=[user.id]),
            'admin_edit_url': reverse('admin:accounts_user_change', args=[user.id]),
        })

    top_students = sorted(
        [s for s in all_students if s['completed_tasks'] > 0],
        key=lambda s: (
            -s['completed_tasks'],
            -(s['accuracy'] if s['accuracy'] is not None else 0),
            s['total_wrong'],
            s['user'].date_joined,
        ),
    )[:10]

    antitop_candidates = [
        s
        for s in all_students
        if s['total_wrong'] > 0
        or s['stuck_tasks'] > 0
        or (s['has_access'] and s['task_progress_percent'] < 100)
    ]
    antitop_students = sorted(
        antitop_candidates,
        key=lambda s: (
            -s['risk_score'],
            -s['total_wrong'],
            s['task_progress_percent'],
            s['user'].date_joined,
        ),
    )[:10]

    # Recent mistakes feed
    recent_errors: list[dict] = []
    for row in stage_rows:
        wrong_cnt = _effective_wrong_count(row)
        if wrong_cnt <= 0:
            continue
        if topic_number is not None and row.task.stage.topic.number != topic_number:
            continue
        ts = _error_timestamp(row)
        recent_errors.append({
            'student_name': row.user.get_full_name(),
            'student_phone': row.user.phone,
            'student_detail_url': reverse('admin_monitoring_student', args=[row.user_id]),
            'location_label': f'Тема №{row.task.stage.topic.number} → Этап {row.task.stage.number} → №{row.task.number}',
            'wrong_attempts': wrong_cnt,
            'attempts': row.attempts,
            'is_completed': row.is_completed,
            'last_error': row.last_error or 'Неверный ответ (детали не сохранены)',
            'answer_preview': _format_answer_preview(row.submitted_answer),
            'timestamp': ts,
        })

    for row in hw_rows:
        wrong_cnt = _effective_wrong_count(row)
        if wrong_cnt <= 0:
            continue
        if topic_number is not None and row.task.topic.number != topic_number:
            continue
        ts = _error_timestamp(row)
        recent_errors.append({
            'student_name': row.user.get_full_name(),
            'student_phone': row.user.phone,
            'student_detail_url': reverse('admin_monitoring_student', args=[row.user_id]),
            'location_label': f'Тема №{row.task.topic.number} → ДЗ №{row.task.number}',
            'wrong_attempts': wrong_cnt,
            'attempts': row.attempts,
            'is_completed': row.is_completed,
            'last_error': row.last_error or 'Неверный ответ (детали не сохранены)',
            'answer_preview': _format_answer_preview(row.submitted_answer),
            'timestamp': ts,
        })

    recent_errors.sort(
        key=lambda item: item['timestamp'].timestamp() if item['timestamp'] else 0,
        reverse=True,
    )
    recent_errors = recent_errors[:25]

    all_students_sorted = sorted(
        all_students,
        key=lambda s: (
            -s['completed_tasks'],
            s['total_wrong'],
            s['full_name'].lower(),
        ),
    )

    avg_progress_percent = (
        int(round(sum(s['task_progress_percent'] for s in all_students) / len(all_students)))
        if all_students
        else 0
    )
    overall_accuracy = (
        max(0, 100 - int(round((total_wrong_all / total_attempts_all) * 100)))
        if total_attempts_all > 0
        else None
    )

    return {
        'topics': topics,
        'selected_topic_number': topic_number,
        'selected_topic_data': selected_topic_data,
        'include_staff': include_staff,
        'summary': {
            'total_students': len(all_students),
            'students_with_access': students_with_access,
            'active_students': active_students,
            'total_topics': len(topics),
            'total_tasks_in_course': total_tasks_in_course,
            'total_completed_tasks': total_completed_tasks,
            'total_attempts': total_attempts_all,
            'total_wrong_attempts': total_wrong_all,
            'overall_accuracy': overall_accuracy,
            'avg_progress_percent': avg_progress_percent,
            'hardest_topic': hardest_topic,
            'easiest_topic': easiest_topic,
        },
        'topics_analysis': topics_analysis,
        'hardest_stages': hardest_stages[:10],
        'problematic_tasks': problematic_tasks[:20],
        'top_students': top_students,
        'antitop_students': antitop_students,
        'all_students': all_students_sorted,
        'recent_errors': recent_errors,
    }


def build_student_monitoring_data(student) -> dict:
    """Build detailed topic-by-topic progress and exact mistake log for a single student."""
    topics = list(
        Topic.objects.filter(is_published=True)
        .prefetch_related('stages__tasks', 'homework_tasks')
        .order_by('number')
    )
    topic_id_to_number = {t.id: t.number for t in topics}
    all_topic_numbers = [t.number for t in topics]
    explicit_ids = set(student.allowed_topics.values_list('id', flat=True))
    allowed_numbers = _get_user_allowed_topic_numbers(
        student,
        topic_id_to_number,
        all_topic_numbers,
        explicit_ids,
    )

    stage_rows = list(
        UserStageTaskProgress.objects.filter(
            user=student,
            task__stage__topic__is_published=True,
        ).select_related('task', 'task__stage', 'task__stage__topic')
    )
    hw_rows = list(
        UserHomeworkTaskProgress.objects.filter(
            user=student,
            task__topic__is_published=True,
        ).select_related('task', 'task__topic')
    )

    stage_by_topic: dict[int, list[UserStageTaskProgress]] = defaultdict(list)
    hw_by_topic: dict[int, list[UserHomeworkTaskProgress]] = defaultdict(list)
    completed_stage_ids: set[int] = set()
    completed_hw_ids: set[int] = set()

    for r in stage_rows:
        stage_by_topic[r.task.stage.topic_id].append(r)
        if r.is_completed:
            completed_stage_ids.add(r.task_id)

    for r in hw_rows:
        hw_by_topic[r.task.topic_id].append(r)
        if r.is_completed:
            completed_hw_ids.add(r.task_id)

    topics_breakdown: list[dict] = []
    total_tasks_course = 0
    total_completed_course = 0
    completed_topics_count = 0

    for topic in topics:
        stages = sorted(topic.stages.all(), key=lambda s: s.number)
        hw_tasks = sorted(topic.homework_tasks.all(), key=lambda h: h.number)
        t_total_tasks = sum(len(s.tasks.all()) for s in stages) + len(hw_tasks)
        total_tasks_course += t_total_tasks

        completed_stages = 0
        for s in stages:
            s_ids = [t.id for t in s.tasks.all()]
            if s_ids and all(tid in completed_stage_ids for tid in s_ids):
                completed_stages += 1

        hw_completed = sum(1 for h in hw_tasks if h.id in completed_hw_ids)
        hw_done = bool(hw_tasks) and hw_completed == len(hw_tasks)
        t_completed_tasks = sum(
            1 for r in stage_by_topic[topic.id] if r.is_completed
        ) + sum(1 for r in hw_by_topic[topic.id] if r.is_completed)
        total_completed_course += t_completed_tasks

        t_is_completed = bool(stages) and completed_stages == len(stages) and hw_done
        if t_is_completed:
            completed_topics_count += 1

        t_rows = [*stage_by_topic[topic.id], *hw_by_topic[topic.id]]
        t_attempts = sum(r.attempts for r in t_rows)
        t_wrong = sum(_effective_wrong_count(r) for r in t_rows)
        t_error_rate = int(round((t_wrong / t_attempts) * 100)) if t_attempts > 0 else 0
        t_progress_pct = (
            int(round((t_completed_tasks / t_total_tasks) * 100))
            if t_total_tasks > 0
            else 0
        )

        topics_breakdown.append({
            'topic': topic,
            'has_access': topic.number in allowed_numbers,
            'completed_stages': completed_stages,
            'total_stages': len(stages),
            'homework_completed': hw_completed,
            'homework_total': len(hw_tasks),
            'completed_tasks': t_completed_tasks,
            'total_tasks': t_total_tasks,
            'progress_percent': t_progress_pct,
            'total_attempts': t_attempts,
            'total_wrong': t_wrong,
            'error_rate': t_error_rate,
            'is_completed': t_is_completed,
        })

    mistakes: list[dict] = []
    for r in stage_rows:
        wrong_cnt = _effective_wrong_count(r)
        if wrong_cnt <= 0 and r.is_completed:
            continue
        if wrong_cnt > 0 or (r.attempts > 0 and not r.is_completed):
            mistakes.append({
                'kind': 'stage',
                'location_label': f'Тема №{r.task.stage.topic.number} → Этап {r.task.stage.number} → Задание №{r.task.number}',
                'task_type_label': TASK_TYPE_LABELS.get(r.task.task_type, r.task.task_type),
                'prompt_short': _truncate(r.task.prompt_ru, 110),
                'wrong_attempts': wrong_cnt,
                'attempts': r.attempts,
                'is_completed': r.is_completed,
                'last_error': r.last_error or ('Не завершено' if not r.is_completed else 'Решено после ошибок'),
                'answer_preview': _format_answer_preview(r.submitted_answer),
                'timestamp': _error_timestamp(r),
                'admin_edit_url': reverse('admin:courses_stagetask_change', args=[r.task_id]),
            })

    for r in hw_rows:
        wrong_cnt = _effective_wrong_count(r)
        if wrong_cnt <= 0 and r.is_completed:
            continue
        if wrong_cnt > 0 or (r.attempts > 0 and not r.is_completed):
            mistakes.append({
                'kind': 'homework',
                'location_label': f'Тема №{r.task.topic.number} → ДЗ №{r.task.number}',
                'task_type_label': TASK_TYPE_LABELS.get(r.task.task_type, r.task.task_type),
                'prompt_short': _truncate(r.task.prompt_ru, 110),
                'wrong_attempts': wrong_cnt,
                'attempts': r.attempts,
                'is_completed': r.is_completed,
                'last_error': r.last_error or ('Не завершено' if not r.is_completed else 'Решено после ошибок'),
                'answer_preview': _format_answer_preview(r.submitted_answer),
                'timestamp': _error_timestamp(r),
                'admin_edit_url': reverse('admin:courses_homeworktask_change', args=[r.task_id]),
            })

    mistakes.sort(
        key=lambda item: (
            item['is_completed'],
            -item['wrong_attempts'],
            -(item['timestamp'].timestamp() if item['timestamp'] else 0),
        )
    )

    all_rows = [*stage_rows, *hw_rows]
    total_attempts = sum(r.attempts for r in all_rows)
    total_wrong = sum(_effective_wrong_count(r) for r in all_rows)
    accuracy = (
        max(0, 100 - int(round((total_wrong / total_attempts) * 100)))
        if total_attempts > 0
        else None
    )
    timestamps = [r.updated_at for r in all_rows if r.updated_at is not None]
    last_activity = max(timestamps) if timestamps else None
    task_progress_percent = (
        int(round((total_completed_course / total_tasks_course) * 100))
        if total_tasks_course > 0
        else 0
    )

    _, current_location = _build_student_current_location(
        completed_stage_ids,
        completed_hw_ids,
        topics,
        allowed_numbers,
    )

    return {
        'student': student,
        'full_name': student.get_full_name(),
        'initials': student.get_initials(),
        'avatar_color': student.get_avatar_color(),
        'access_label': _summarize_access_label(student, allowed_numbers, len(topics)),
        'current_location': current_location,
        'completed_topics': completed_topics_count,
        'total_topics': len(topics),
        'completed_tasks': total_completed_course,
        'total_tasks': total_tasks_course,
        'task_progress_percent': task_progress_percent,
        'total_attempts': total_attempts,
        'total_wrong': total_wrong,
        'accuracy': accuracy,
        'last_activity': last_activity,
        'topics_breakdown': topics_breakdown,
        'mistakes': mistakes,
        'stuck_count': sum(1 for m in mistakes if not m['is_completed']),
    }
