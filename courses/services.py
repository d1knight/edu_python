"""Business logic for double-lock access control and progress computation."""

from __future__ import annotations

from dataclasses import dataclass

from courses.models import (
    HomeworkTask,
    Stage,
    StageTask,
    Topic,
    UserHomeworkTaskProgress,
    UserStageTaskProgress,
)


@dataclass
class UserProgressSnapshot:
    """In-memory snapshot of completed stage and homework task IDs for fast lookup."""

    completed_stage_task_ids: set[int]
    completed_homework_task_ids: set[int]


def get_user_snapshot(user) -> UserProgressSnapshot:
    """Fetch all completed stage/homework task IDs for a user in two queries."""
    if not user or not user.is_authenticated:
        return UserProgressSnapshot(set(), set())
    stage_ids = set(
        UserStageTaskProgress.objects.filter(user=user, is_completed=True).values_list('task_id', flat=True)
    )
    hw_ids = set(
        UserHomeworkTaskProgress.objects.filter(user=user, is_completed=True).values_list('task_id', flat=True)
    )
    return UserProgressSnapshot(stage_ids, hw_ids)


def _stage_progress_from_ids(stage: Stage, completed_stage_task_ids: set[int]) -> dict:
    task_ids = list(stage.tasks.values_list('id', flat=True))
    total = len(task_ids)
    completed = sum(1 for tid in task_ids if tid in completed_stage_task_ids)
    percent = int(round((completed / total) * 100)) if total > 0 else 0
    return {
        'completed': completed,
        'total': total,
        'percent': percent,
        'is_completed': total > 0 and completed == total,
    }


def _homework_progress_from_ids(topic: Topic, completed_homework_task_ids: set[int]) -> dict:
    hw_ids = list(topic.homework_tasks.values_list('id', flat=True))
    total = len(hw_ids)
    completed = sum(1 for hid in hw_ids if hid in completed_homework_task_ids)
    percent = int(round((completed / total) * 100)) if total > 0 else 0
    return {
        'completed': completed,
        'total': total,
        'percent': percent,
        'is_completed': total > 0 and completed == total,
    }


def _topic_progress_from_snapshot(topic: Topic, snapshot: UserProgressSnapshot) -> dict:
    stages = list(topic.stages.prefetch_related('tasks').order_by('number'))
    completed_stages = 0
    for st in stages:
        st_ids = [task.id for task in st.tasks.all()]
        if st_ids and all(tid in snapshot.completed_stage_task_ids for tid in st_ids):
            completed_stages += 1

    hw_ids = list(topic.homework_tasks.values_list('id', flat=True))
    hw_completed_count = sum(1 for hid in hw_ids if hid in snapshot.completed_homework_task_ids)
    hw_is_completed = len(hw_ids) > 0 and hw_completed_count == len(hw_ids)

    total_units = len(stages) + 1  # All stages + Homework
    completed_units = completed_stages + (1 if hw_is_completed else 0)
    percent = int(round((completed_units / total_units) * 100)) if total_units > 0 else 0
    is_completed = len(stages) > 0 and completed_stages == len(stages) and hw_is_completed

    return {
        'completed_stages': completed_stages,
        'total_stages': len(stages),
        'homework_completed': hw_completed_count,
        'homework_total': len(hw_ids),
        'homework_is_completed': hw_is_completed,
        'completed_units': completed_units,
        'total_units': total_units,
        'percent': percent,
        'is_completed': is_completed,
    }


def get_stage_progress(user, stage: Stage, snapshot: UserProgressSnapshot | None = None) -> dict:
    snap = snapshot or get_user_snapshot(user)
    return _stage_progress_from_ids(stage, snap.completed_stage_task_ids)


def get_homework_progress(user, topic: Topic, snapshot: UserProgressSnapshot | None = None) -> dict:
    snap = snapshot or get_user_snapshot(user)
    return _homework_progress_from_ids(topic, snap.completed_homework_task_ids)


def get_topic_progress(user, topic: Topic, snapshot: UserProgressSnapshot | None = None) -> dict:
    snap = snapshot or get_user_snapshot(user)
    return _topic_progress_from_snapshot(topic, snap)


def get_course_progress(user, snapshot: UserProgressSnapshot | None = None) -> dict:
    """Compute overall course completion (% and completed topics count)."""
    snap = snapshot or get_user_snapshot(user)
    topics = list(Topic.objects.filter(is_published=True).order_by('number'))
    total_topics = len(topics)
    completed_topics = 0
    for topic in topics:
        if _topic_progress_from_snapshot(topic, snap)['is_completed']:
            completed_topics += 1
    percent = int(round((completed_topics / total_topics) * 100)) if total_topics > 0 else 0
    return {
        'completed_topics': completed_topics,
        'total_topics': total_topics,
        'percent': percent,
    }


def get_topic_access(user, topic: Topic, snapshot: UserProgressSnapshot | None = None) -> dict:
    """Enforce the Double Lock on a Topic:
    1) Admin grant (full access or topic number inside [access_from_topic..access_to_topic]).
    2) Strict sequential order: all earlier accessible topics must be fully completed.
    """
    snap = snapshot or get_user_snapshot(user)

    if not user.has_admin_access_to_topic(topic.number):
        if not user.has_any_access():
            return {
                'can_access': False,
                'status': 'locked_no_access',
                'reason_key': 'lock_no_access',
                'blocking_topic': None,
            }
        return {
            'can_access': False,
            'status': 'locked_admin_range',
            'reason_key': 'lock_admin_range',
            'blocking_topic': None,
        }

    prior_topics = Topic.objects.filter(
        is_published=True,
        number__lt=topic.number,
    ).order_by('number')

    for prev_topic in prior_topics:
        if (
            user.has_admin_access_to_topic(prev_topic.number)
            and not _topic_progress_from_snapshot(prev_topic, snap)['is_completed']
        ):
            return {
                'can_access': False,
                'status': 'locked_previous_topic',
                'reason_key': 'lock_previous_topic',
                'blocking_topic': prev_topic,
            }

    progress = _topic_progress_from_snapshot(topic, snap)
    return {
        'can_access': True,
        'status': 'completed' if progress['is_completed'] else 'available',
        'reason_key': '',
        'blocking_topic': None,
    }


def get_stage_access(user, stage: Stage, snapshot: UserProgressSnapshot | None = None) -> dict:
    """Enforce Topic Double Lock AND strict stage order (Stage N+1 requires all 10 tasks of Stage N)."""
    snap = snapshot or get_user_snapshot(user)
    topic_access = get_topic_access(user, stage.topic, snapshot=snap)
    if not topic_access['can_access']:
        return {
            **topic_access,
            'blocking_stage': None,
        }

    prior_stages = Stage.objects.filter(
        topic=stage.topic,
        number__lt=stage.number,
    ).prefetch_related('tasks').order_by('number')

    for prev_stage in prior_stages:
        prev_ids = [t.id for t in prev_stage.tasks.all()]
        if not prev_ids or not all(tid in snap.completed_stage_task_ids for tid in prev_ids):
            return {
                'can_access': False,
                'status': 'locked_previous_stage',
                'reason_key': 'lock_previous_stage',
                'blocking_topic': None,
                'blocking_stage': prev_stage,
            }

    st_prog = _stage_progress_from_ids(stage, snap.completed_stage_task_ids)
    return {
        'can_access': True,
        'status': 'completed' if st_prog['is_completed'] else 'available',
        'reason_key': '',
        'blocking_topic': None,
        'blocking_stage': None,
    }


def get_homework_access(user, topic: Topic, snapshot: UserProgressSnapshot | None = None) -> dict:
    """Enforce Topic Double Lock AND require all stages in the topic to be completed."""
    snap = snapshot or get_user_snapshot(user)
    topic_access = get_topic_access(user, topic, snapshot=snap)
    if not topic_access['can_access']:
        return {
            **topic_access,
            'blocking_stage': None,
        }

    stages = list(topic.stages.prefetch_related('tasks').order_by('number'))
    if not stages:
        return {
            'can_access': False,
            'status': 'locked_homework_stages',
            'reason_key': 'lock_homework_stages',
            'blocking_topic': None,
            'blocking_stage': None,
        }

    for st in stages:
        st_ids = [t.id for t in st.tasks.all()]
        if not st_ids or not all(tid in snap.completed_stage_task_ids for tid in st_ids):
            return {
                'can_access': False,
                'status': 'locked_homework_stages',
                'reason_key': 'lock_homework_stages',
                'blocking_topic': None,
                'blocking_stage': st,
            }

    hw_prog = _homework_progress_from_ids(topic, snap.completed_homework_task_ids)
    return {
        'can_access': True,
        'status': 'completed' if hw_prog['is_completed'] else 'available',
        'reason_key': '',
        'blocking_topic': None,
        'blocking_stage': None,
    }


def get_dashboard_topics(user) -> list[dict]:
    """Return all published topics with their access status and progress summary."""
    snap = get_user_snapshot(user)
    topics = Topic.objects.filter(is_published=True).prefetch_related('stages__tasks', 'homework_tasks').order_by('number')
    items = []
    for topic in topics:
        access = get_topic_access(user, topic, snapshot=snap)
        progress = _topic_progress_from_snapshot(topic, snap)
        items.append({
            'topic': topic,
            'access': access,
            'progress': progress,
        })
    return items
