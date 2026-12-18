"""Comprehensive tests for double-lock access, stage/homework locks, 4 task types, i18n, and topic loader."""

import json
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from core.i18n import STAGE_CELEBRATIONS
from courses.models import (
    BaseTask,
    HomeworkTask,
    Stage,
    StageTask,
    Topic,
    UserHomeworkTaskProgress,
    UserStageTaskProgress,
)
from courses.services import get_course_progress, get_topic_access

User = get_user_model()


def _create_full_topic(number: int, title_ru: str) -> Topic:
    """Helper to create a valid Topic with 2 stages (10 tasks each) + 5 homework tasks."""
    topic = Topic.objects.create(
        number=number,
        title_ru=title_ru,
        title_uz=f'{title_ru} (UZ)',
        title_kaa=f'{title_ru} (KAA)',
        is_published=True,
    )
    for st_num in (1, 2):
        stage = Stage.objects.create(
            topic=topic,
            number=st_num,
            title_ru=f'Этап {st_num}',
            title_uz=f'{st_num}-bosqich',
            title_kaa=f'{st_num}-basqısh',
            theory_ru='Теория',
            theory_uz='Nazariya',
            theory_kaa='Teoriya',
        )
        for t_num in range(1, 11):
            StageTask.objects.create(
                stage=stage,
                number=t_num,
                task_type=BaseTask.TASK_OUTPUT_PREDICT,
                prompt_ru=f'Задание {t_num}',
                prompt_uz=f'Topshiriq {t_num}',
                prompt_kaa=f'Tapsırma {t_num}',
                correct_answer={'accepted': [str(t_num)]},
            )

    for hw_num in range(1, 6):
        HomeworkTask.objects.create(
            topic=topic,
            number=hw_num,
            task_type=BaseTask.TASK_OUTPUT_PREDICT,
            prompt_ru=f'ДЗ {hw_num}',
            prompt_uz=f'Uy vazifasi {hw_num}',
            prompt_kaa=f'Úy tapsırması {hw_num}',
            correct_answer={'accepted': [str(hw_num)]},
        )
    return topic


class CoursePlatformTests(TestCase):
    """End-to-end tests for course locks, i18n, task validation, Jazzmin, and JSON loader."""

    def setUp(self):
        self.topic1_path = Path(settings.BASE_DIR) / 'data' / 'topics' / 'topic_01.json'
        call_command('load_topic', str(self.topic1_path))
        self.topic1 = Topic.objects.get(number=1)
        self.topic2 = _create_full_topic(2, 'Типы данных')

        self.student = User.objects.create_user(
            phone='+998901234567',
            first_name='Тимур',
            last_name='Бердиев',
            password='Password123!',
            preferred_language='ru',
        )
        self.client = Client()
        self.client.force_login(self.student)

    def _code_solution_for(self, task: BaseTask, lang: str = 'ru') -> str:
        """Return syntactically valid Python code satisfying the task's required_patterns."""
        cfg = task.get_correct_config(lang)
        patterns = cfg.get('required_patterns', [])
        lines = ['# solution']
        joined = ' '.join(patterns)
        if 'yabloko' in joined:
            lines.append('yabloko = granat = banan = "Фрукт"')
        if 'olma' in joined:
            lines.append('olma = anor = banan = "Meva"')
        if 'alma' in joined:
            lines.append('alma = anar = banan = "Miywe"')
        if 'b, a' in joined or 'b\\s*,\\s*a' in joined:
            lines.append('a = 5\nb = 10\na, b = b, a')
        if 'den' in joined:
            lines.append('den, mesyats, god = 26, 10, 2026\nprint(den, mesyats, god, sep=".")')
        elif 'oy' in joined:
            lines.append('kun, oy, yil = 26, 10, 2026\nprint(kun, oy, yil, sep=".")')
        elif 'sep' in joined:
            lines.append('kun, ay, jil = 26, 10, 2026\nprint(kun, ay, jil, sep=".")')
        if 'end' in joined:
            lines.append('print("Python", end=" -> ")\nprint("OK")')
        if '20' in joined:
            lines.append('print("=" * 20)')
        if '25' in joined:
            lines.append('print("=" * 25)')
        if '\\+' in joined:
            lines.append('print("A" + "B")')
        if 'f[' in joined or ':,\\s*' in joined:
            lines.append('x = 10500000\nprint(f"{x:,}")')
        if 'int\\s*' in joined:
            lines.append('v = int(input("n: "))')
        elif 'input' in joined:
            lines.append('v = input("q: ")')
        if 'Отладка' in joined:
            lines.append('# print("Отладка")')
        elif 'Tekshiruv' in joined:
            lines.append('# print("Tekshiruv")')
        elif 'Tekseriw' in joined:
            lines.append('# print("Tekseriw")')
        if '"""' in joined:
            lines.append('"""doc"""')
        if 'print\\s*\\(' in joined:
            lines.append('print("ok")')
        return '\n'.join(lines)

    def _solve_stage(self, stage: Stage, use_demo_answers: bool = True, lang: str = 'ru'):
        """Solve all 10 tasks of a stage via the real POST endpoint."""
        responses = []
        for task in stage.tasks.order_by('number'):
            cfg = task.get_correct_config(lang)
            url = reverse('courses:submit_stage_task', args=[task.id])
            if task.task_type == BaseTask.TASK_MULTIPLE_CHOICE:
                payload = {'answer': cfg['option_id']}
            elif task.task_type == BaseTask.TASK_OUTPUT_PREDICT:
                val = cfg['accepted'][0] if use_demo_answers else str(task.number)
                payload = {'answer': val}
            elif task.task_type == BaseTask.TASK_FILL_BLANK:
                if 'blanks' in cfg:
                    payload = {'blanks': [choices[0] for choices in cfg['blanks']]}
                else:
                    payload = {'answer': cfg['accepted'][0]}
            else:
                payload = {'code': self._code_solution_for(task, lang=lang), 'pyodide_passed': True}
            resp = self.client.post(url, data=json.dumps(payload), content_type='application/json')
            responses.append(resp)
        return responses

    def _solve_homework(self, topic: Topic, lang: str = 'ru'):
        responses = []
        for task in topic.homework_tasks.order_by('number'):
            cfg = task.get_correct_config(lang)
            url = reverse('courses:submit_homework_task', args=[task.id])
            if task.task_type == BaseTask.TASK_MULTIPLE_CHOICE:
                payload = {'answer': cfg['option_id']}
            elif task.task_type == BaseTask.TASK_OUTPUT_PREDICT:
                payload = {'answer': cfg['accepted'][0]}
            elif task.task_type == BaseTask.TASK_FILL_BLANK:
                if 'blanks' in cfg:
                    payload = {'blanks': [choices[0] for choices in cfg['blanks']]}
                else:
                    payload = {'answer': cfg['accepted'][0]}
            else:
                payload = {'code': self._code_solution_for(task, lang=lang), 'pyodide_passed': True}
            resp = self.client.post(url, data=json.dumps(payload), content_type='application/json')
            responses.append(resp)
        return responses

    def test_language_switching_and_localized_topic_titles(self):
        dashboard_url = reverse('courses:dashboard')
        resp_ru = self.client.get(dashboard_url)
        self.assertContains(resp_ru, 'Тема №1: Переменные, комментарии и синтаксис языка')

        self.client.post(reverse('set_language'), {'lang': 'uz', 'next': dashboard_url})
        resp_uz = self.client.get(dashboard_url)
        self.assertContains(resp_uz, "1-mavzu: O&#x27;zgaruvchilar, izohlar va til sintaksisi")

        self.client.post(reverse('set_language'), {'lang': 'kaa', 'next': dashboard_url})
        resp_kaa = self.client.get(dashboard_url)
        self.assertContains(resp_kaa, '1-tema: Ózgeriwshiler, kommentariyalar hám til sintaksisi')

        self.student.refresh_from_db()
        self.assertEqual(self.student.preferred_language, 'kaa')

    def test_double_lock_no_access_blocks_everything(self):
        # Dashboard shows all topics (with waiting banner), but direct access returns 403
        dash = self.client.get(reverse('courses:dashboard'))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, 'Тема №1: Переменные, комментарии и синтаксис языка')
        self.assertContains(dash, 'Тема №2: Типы данных')

        self.assertEqual(
            self.client.get(reverse('courses:topic_detail', args=[1])).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse('courses:stage_detail', args=[1, 1])).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse('courses:homework_detail', args=[1])).status_code,
            403,
        )

    def test_stage_and_homework_sequential_locks_and_celebrations(self):
        self.student.has_full_access = True
        self.student.save()

        # Topic 2 is locked until Topic 1 is finished
        self.assertEqual(self.client.get(reverse('courses:topic_detail', args=[2])).status_code, 403)
        # Stage 2 of Topic 1 is locked until Stage 1's 10 tasks are done
        self.assertEqual(self.client.get(reverse('courses:stage_detail', args=[1, 2])).status_code, 403)
        # Homework of Topic 1 is locked until both stages are done
        self.assertEqual(self.client.get(reverse('courses:homework_detail', args=[1])).status_code, 403)

        # Verify Stage 1 renders Russian localized inline code and Homework roadmap
        stage1_resp = self.client.get(reverse('courses:stage_detail', args=[1, 1]))
        self.assertContains(stage1_resp, '<code class="inline-code">imya_studenta = &quot;Айбек&quot;</code>')
        self.assertContains(stage1_resp, 'topic-roadmap')
        self.assertContains(stage1_resp, 'Домашнее задание (0/5)')

        # Solve all stages of Topic 1 sequentially (Stage N+1 unlocks only after Stage N's 10 tasks)
        stages = list(self.topic1.stages.order_by('number'))
        self.assertEqual(len(stages), 7)
        for idx, stage in enumerate(stages):
            resps = self._solve_stage(stage)
            self.assertTrue(all(r.status_code == 200 and r.json()['is_correct'] for r in resps))
            last = resps[-1].json()
            self.assertTrue(last['stage_completed_now'])
            self.assertEqual(last['stage_progress']['completed'], 10)
            if idx == 0:
                expected_variants = [msg.format(name=self.student.first_name) for msg in STAGE_CELEBRATIONS['ru']]
                self.assertIn(last['celebration_message'], expected_variants)
            if idx < len(stages) - 1:
                next_st = stages[idx + 1]
                self.assertEqual(
                    self.client.get(reverse('courses:stage_detail', args=[1, next_st.number])).status_code,
                    200,
                )
                self.assertEqual(self.client.get(reverse('courses:homework_detail', args=[1])).status_code, 403)

        # Verify stage 5 (input()) serializes localized mock_inputs in HTML template
        stage5_resp = self.client.get(reverse('courses:stage_detail', args=[1, 5]))
        self.assertContains(stage5_resp, '"mock_inputs"')
        self.assertContains(stage5_resp, 'Муйнак')

        # Now Homework is unlocked, Topic 2 is still locked until Homework finishes
        hw_page = self.client.get(reverse('courses:homework_detail', args=[1]))
        self.assertEqual(hw_page.status_code, 200)
        self.assertContains(hw_page, '"mock_inputs"')
        self.assertEqual(self.client.get(reverse('courses:topic_detail', args=[2])).status_code, 403)

        # Solve all 5 homework tasks
        hw_resps = self._solve_homework(self.topic1)
        self.assertTrue(all(r.status_code == 200 and r.json()['is_correct'] for r in hw_resps))
        last_hw = hw_resps[-1].json()
        self.assertTrue(last_hw['topic_completed_now'])
        self.assertIn('Тема №1: Переменные, комментарии и синтаксис языка', last_hw['celebration_message'])
        self.assertEqual(get_course_progress(self.student)['completed_topics'], 1)
        self.assertEqual(get_course_progress(self.student)['percent'], 50)

        # Now Topic 2 is unlocked!
        self.assertEqual(self.client.get(reverse('courses:topic_detail', args=[2])).status_code, 200)

    def test_localized_variables_and_values_across_languages(self):
        self.student.has_full_access = True
        self.student.save()

        stage1_url = reverse('courses:stage_detail', args=[1, 1])

        # Russian
        resp_ru = self.client.get(stage1_url)
        self.assertContains(resp_ru, 'imya_studenta')
        self.assertContains(resp_ru, 'yabloko = granat = banan')
        self.assertNotContains(resp_ru, 'student_ati')

        # Uzbek
        self.client.post(reverse('set_language'), {'lang': 'uz', 'next': stage1_url})
        resp_uz = self.client.get(stage1_url)
        self.assertContains(resp_uz, 'talaba_ismi')
        self.assertContains(resp_uz, 'olma = anor = banan')
        self.assertNotContains(resp_uz, 'student_ati')

        # Verify Uzbek fill_blank task #6 validates against Uzbek answer "Meva"
        task6 = self.topic1.stages.get(number=1).tasks.get(number=6)
        ok_uz = self.client.post(
            reverse('courses:submit_stage_task', args=[task6.id]),
            data=json.dumps({'blanks': ['=', '"Meva"']}),
            content_type='application/json',
        )
        self.assertTrue(ok_uz.json()['is_correct'])

        # Karakalpak
        self.client.post(reverse('set_language'), {'lang': 'kaa', 'next': stage1_url})
        resp_kaa = self.client.get(stage1_url)
        self.assertContains(resp_kaa, 'student_ati')
        self.assertContains(resp_kaa, 'alma = anar = banan')

    def test_partial_access_range_locks_next_topic_after_completion(self):
        # Admin grants range 1-1 only
        self.student.has_full_access = False
        self.student.access_from_topic = 1
        self.student.access_to_topic = 1
        self.student.save()

        for stage in self.topic1.stages.order_by('number'):
            self._solve_stage(stage)
        hw_resps = self._solve_homework(self.topic1)
        last_hw = hw_resps[-1].json()
        self.assertTrue(last_hw['topic_completed_now'])
        self.assertTrue(bool(last_hw['next_topic_notice']))

        access2 = get_topic_access(self.student, self.topic2)
        self.assertFalse(access2['can_access'])
        self.assertEqual(access2['status'], 'locked_admin_range')
        self.assertEqual(self.client.get(reverse('courses:topic_detail', args=[2])).status_code, 403)

    def test_checkbox_allowed_topics_double_lock(self):
        # Checking only Topic 1 opens Topic 1 and keeps Topic 2 locked
        self.student.allowed_topics.add(self.topic1)
        self.assertEqual(self.client.get(reverse('courses:topic_detail', args=[1])).status_code, 200)
        self.assertEqual(self.client.get(reverse('courses:topic_detail', args=[2])).status_code, 403)
        self.assertEqual(get_topic_access(self.student, self.topic2)['status'], 'locked_admin_range')

        # Checking Topic 2 too still enforces sequential lock until Topic 1 finishes
        self.student.allowed_topics.add(self.topic2)
        self.assertEqual(get_topic_access(self.student, self.topic2)['status'], 'locked_previous_topic')
        self.assertEqual(self.client.get(reverse('courses:topic_detail', args=[2])).status_code, 403)

        for stage in self.topic1.stages.order_by('number'):
            self._solve_stage(stage)
        self._solve_homework(self.topic1)

        # Now Topic 2 unlocks!
        self.assertEqual(self.client.get(reverse('courses:topic_detail', args=[2])).status_code, 200)

    def test_code_task_ast_syntax_check_and_pyodide_flag(self):
        self.student.has_full_access = True
        self.student.save()
        code_task = self.topic1.stages.get(number=1).tasks.filter(task_type=BaseTask.TASK_CODE).first()
        url = reverse('courses:submit_stage_task', args=[code_task.id])

        # Syntax error rejected cleanly without exec()
        bad_syntax = self.client.post(
            url,
            data=json.dumps({'code': 'def broken(:', 'pyodide_passed': True}),
            content_type='application/json',
        )
        self.assertEqual(bad_syntax.status_code, 200)
        self.assertFalse(bad_syntax.json()['is_correct'])
        self.assertIn('Синтаксическая ошибка Python', bad_syntax.json()['message'])

        # Valid syntax but failed Pyodide assertion rejected
        failed_pyodide = self.client.post(
            url,
            data=json.dumps({'code': 'language = "JS"', 'pyodide_passed': False, 'pyodide_error': 'AssertionError'}),
            content_type='application/json',
        )
        self.assertFalse(failed_pyodide.json()['is_correct'])

    def test_load_topic_idempotency_preserves_progress_and_other_topics(self):
        self.student.has_full_access = True
        self.student.save()

        task1 = self.topic1.stages.get(number=1).tasks.get(number=1)
        UserStageTaskProgress.objects.create(user=self.student, task=task1, is_completed=True, attempts=1)
        hw1 = self.topic1.homework_tasks.get(number=1)
        UserHomeworkTaskProgress.objects.create(user=self.student, task=hw1, is_completed=True, attempts=1)

        # Reload Topic 1
        call_command('load_topic', str(self.topic1_path))

        self.assertTrue(UserStageTaskProgress.objects.filter(user=self.student, task=task1, is_completed=True).exists())
        self.assertTrue(UserHomeworkTaskProgress.objects.filter(user=self.student, task=hw1, is_completed=True).exists())
        self.assertTrue(Topic.objects.filter(number=2, title_ru='Типы данных').exists())

    def test_jazzmin_course_admin_pages_render(self):
        admin_user = User.objects.create_superuser(
            phone='+998900000077',
            first_name='Course',
            last_name='Admin',
            password='AdminPass123!',
        )
        self.client.force_login(admin_user)
        for url in (
            reverse('admin:index'),
            reverse('admin:courses_topic_changelist'),
            reverse('admin:courses_topic_change', args=[self.topic1.pk]),
            reverse('admin:courses_stage_changelist'),
            reverse('admin:courses_stage_change', args=[self.topic1.stages.first().pk]),
        ):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f'Admin URL failed: {url}')

    def test_load_topic_02_and_localized_variables(self):
        topic2_path = Path(settings.BASE_DIR) / 'data' / 'topics' / 'topic_02.json'
        call_command('load_topic', str(topic2_path))

        t1 = Topic.objects.get(number=1)
        t2 = Topic.objects.get(number=2)
        self.assertEqual(t1.stages.count(), 7)
        self.assertEqual(StageTask.objects.filter(stage__topic=t1).count(), 70)
        self.assertEqual(t1.homework_tasks.count(), 5)

        self.assertEqual(t2.title_ru, 'Числовые типы и арифметические операции')
        self.assertEqual(t2.title_uz, 'Son turlari va arifmetik amallar')
        self.assertEqual(t2.title_kaa, 'San túrleri hám arifmetikalıq ámeller')
        self.assertEqual(t2.stages.count(), 6)
        self.assertEqual(StageTask.objects.filter(stage__topic=t2).count(), 60)
        self.assertEqual(t2.homework_tasks.count(), 5)

        self.student.has_full_access = True
        self.student.save()
        for task in StageTask.objects.filter(stage__topic=t1):
            UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)
        for hw in HomeworkTask.objects.filter(topic=t1):
            UserHomeworkTaskProgress.objects.create(user=self.student, task=hw, is_completed=True, attempts=1)

        # Complete Stage 1 of Topic 2 so Stage 2 unlocks
        for task in t2.stages.get(number=1).tasks.all():
            UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)

        set_lang_url = reverse('set_language')
        stage2_url = reverse('courses:stage_detail', args=[2, 2])

        self.client.post(set_lang_url, {'lang': 'ru', 'next': stage2_url})
        resp_ru = self.client.get(stage2_url)
        self.assertEqual(resp_ru.status_code, 200)
        self.assertContains(resp_ru, 'naselenie = 1_200_000')
        self.assertNotContains(resp_ru, 'xaliq_sani')

        self.client.post(set_lang_url, {'lang': 'uz', 'next': stage2_url})
        resp_uz = self.client.get(stage2_url)
        self.assertEqual(resp_uz.status_code, 200)
        self.assertContains(resp_uz, 'aholi_soni = 1_200_000')
        self.assertNotContains(resp_uz, 'xaliq_sani')

        self.client.post(set_lang_url, {'lang': 'kaa', 'next': stage2_url})
        resp_kaa = self.client.get(stage2_url)
        self.assertEqual(resp_kaa.status_code, 200)
        self.assertContains(resp_kaa, 'xaliq_sani = 1_200_000')

    def test_single_blank_fill_blank_accepts_answer_payload(self):
        from core.i18n import get_translations
        from courses.validators import evaluate_task_submission

        for fname in ('topic_02.json', 'topic_03.json'):
            call_command('load_topic', str(Path(settings.BASE_DIR) / 'data' / 'topics' / fname))

        t1 = Topic.objects.get(number=1)
        t2 = Topic.objects.get(number=2)
        self.student.has_full_access = True
        self.student.save()
        for task in StageTask.objects.filter(stage__topic=t1):
            UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)
        for hw in HomeworkTask.objects.filter(topic=t1):
            UserHomeworkTaskProgress.objects.create(user=self.student, task=hw, is_completed=True, attempts=1)

        task7 = t2.stages.get(number=1).tasks.get(number=7)
        submit_url = reverse('courses:submit_stage_task', args=[task7.id])
        t_ru = get_translations('ru')

        empty_resp = self.client.post(
            submit_url,
            data=json.dumps({'answer': '   '}),
            content_type='application/json',
        )
        self.assertFalse(empty_resp.json()['is_correct'])
        self.assertEqual(empty_resp.json()['message'], t_ru['empty_answer_error'])

        wrong_resp = self.client.post(
            submit_url,
            data=json.dumps({'answer': 'null'}),
            content_type='application/json',
        )
        self.assertFalse(wrong_resp.json()['is_correct'])
        self.assertEqual(wrong_resp.json()['message'], t_ru['wrong_feedback'])

        ok_resp = self.client.post(
            submit_url,
            data=json.dumps({'answer': 'None'}),
            content_type='application/json',
        )
        self.assertEqual(ok_resp.status_code, 200)
        self.assertTrue(ok_resp.json()['is_correct'])

        # Every single-blank task in Topics 2 and 3 must pass with {"answer": <expected>}
        for topic_num in (2, 3):
            for task in StageTask.objects.filter(stage__topic__number=topic_num, task_type=BaseTask.TASK_FILL_BLANK):
                for lang in ('ru', 'uz', 'kaa'):
                    cfg = task.get_correct_config(lang)
                    if cfg.get('blanks') and len(cfg['blanks']) == 1:
                        expected = cfg['blanks'][0]
                        ans = expected[0] if isinstance(expected, list) else expected
                        result = evaluate_task_submission(task, {'answer': ans}, lang=lang)
                        self.assertTrue(result['is_correct'], f'Failed single blank {task} ({lang}): {result}')

    def test_multiple_choice_unwraps_nested_text_dicts_and_all_topics(self):
        from courses.views import _serialize_task_for_template

        call_command('load_all_topics')
        self.student.has_full_access = True
        self.student.save()

        # Verify legacy nested dict format is unwrapped cleanly even without reload
        t2_stage2 = Topic.objects.get(number=2).stages.get(number=2)
        mc_task = t2_stage2.tasks.get(number=1)
        mc_task.options = {
            'choices': [
                {'id': 'a', 'text': {'ru': 'Вариант RU', 'uz': 'Variant UZ', 'kaa': 'Variant KAA'}},
            ]
        }
        mc_task.save(update_fields=['options'])
        self.assertEqual(
            _serialize_task_for_template(mc_task, None, 'ru')['mc_options'][0]['text'],
            'Вариант RU',
        )
        self.assertEqual(
            _serialize_task_for_template(mc_task, None, 'kaa')['mc_options'][0]['text'],
            'Variant KAA',
        )

        # Reload normalized JSONs and verify zero raw dicts in any topic's multiple_choice options
        call_command('load_topic', str(Path(settings.BASE_DIR) / 'data' / 'topics' / 'topic_02.json'))
        mc_task.refresh_from_db()
        for cls in (StageTask, HomeworkTask):
            for task in cls.objects.filter(task_type=BaseTask.TASK_MULTIPLE_CHOICE):
                for lang in ('ru', 'uz', 'kaa'):
                    serialized = _serialize_task_for_template(task, None, lang)
                    for opt in serialized['mc_options']:
                        self.assertIsInstance(opt['text'], str)
                        self.assertNotIn("'ru':", opt['text'])

        # Unlock Topic 2 Stage 2 and verify rendered HTML has clean label (no dict text)
        t1 = Topic.objects.get(number=1)
        for task in StageTask.objects.filter(stage__topic=t1):
            UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)
        for hw in HomeworkTask.objects.filter(topic=t1):
            UserHomeworkTaskProgress.objects.create(user=self.student, task=hw, is_completed=True, attempts=1)
        for task in Topic.objects.get(number=2).stages.get(number=1).tasks.all():
            UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)

        resp = self.client.get(reverse('courses:stage_detail', args=[2, 2]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "&lt;class &#x27;float&#x27;&gt;")
        self.assertNotContains(resp, "&#x27;ru&#x27;:")

    def test_type_output_predict_accepts_short_type_and_class_format(self):
        from courses.validators import evaluate_task_submission

        for fname in ('topic_02.json', 'topic_06.json'):
            call_command('load_topic', str(Path(settings.BASE_DIR) / 'data' / 'topics' / fname))

        task4 = Topic.objects.get(number=2).stages.get(number=2).tasks.get(number=4)
        self.assertTrue(evaluate_task_submission(task4, {'answer': 'str'}, lang='ru')['is_correct'])
        self.assertTrue(evaluate_task_submission(task4, {'answer': "<class 'str'>"}, lang='ru')['is_correct'])
        self.assertFalse(evaluate_task_submission(task4, {'answer': 'int'}, lang='ru')['is_correct'])

        t6_task4 = Topic.objects.get(number=6).stages.get(number=1).tasks.get(number=4)
        self.assertTrue(evaluate_task_submission(t6_task4, {'answer': 'int\ntuple'}, lang='ru')['is_correct'])
        self.assertTrue(
            evaluate_task_submission(t6_task4, {'answer': "<class 'int'>\n<class 'tuple'>"}, lang='ru')['is_correct']
        )
        self.assertFalse(evaluate_task_submission(t6_task4, {'answer': 'tuple\nint'}, lang='ru')['is_correct'])

    def test_multiline_output_predict_renders_textarea_and_validates_newlines(self):
        self.student.has_full_access = True
        self.student.save()

        # Unlock Topic 1 Stage 5 by completing Stages 1..4
        for stage_num in range(1, 5):
            for task in self.topic1.stages.get(number=stage_num).tasks.all():
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)

        stage5 = self.topic1.stages.get(number=5)
        task4 = stage5.tasks.get(number=4)
        resp = self.client.get(reverse('courses:stage_detail', args=[1, 5]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'class="form-input output-predict-textarea"')
        self.assertContains(resp, 'type="text"')

        submit_url = reverse('courses:submit_stage_task', args=[task4.id])
        single_line_resp = self.client.post(
            submit_url,
            data=json.dumps({'answer': 'Привет, Расул! Вам 19 лет.'}),
            content_type='application/json',
        )
        self.assertEqual(single_line_resp.status_code, 200)
        single_data = single_line_resp.json()
        self.assertFalse(single_data['is_correct'])
        self.assertIn('Разделите строки клавишей Enter', single_data['message'])

        multi_line_resp = self.client.post(
            submit_url,
            data=json.dumps({'answer': 'Привет, Расул!\nВам 19 лет.'}),
            content_type='application/json',
        )
        self.assertEqual(multi_line_resp.status_code, 200)
        self.assertTrue(multi_line_resp.json()['is_correct'])

    def test_space_tolerant_validation_across_tasks(self):
        call_command('load_topic', str(Path(settings.BASE_DIR) / 'data' / 'topics' / 'topic_02.json'))
        t1 = self.topic1
        t2 = Topic.objects.get(number=2)

        self.student.has_full_access = True
        self.student.save()

        # Unlock Topic 1 Stages 1..4 and Topic 2 Stages 1..3
        for task in StageTask.objects.filter(stage__topic=t1):
            if task.stage.number <= 3:
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)

        # 1. fill_blank with extra spaces (Topic 1 Stage 1 Task 6)
        fill_task = t1.stages.get(number=1).tasks.get(number=6)
        fill_resp = self.client.post(
            reverse('courses:submit_stage_task', args=[fill_task.id]),
            data=json.dumps({'blanks': [' = ', ' "Фрукт" ']}),
            content_type='application/json',
        )
        self.assertTrue(fill_resp.json()['is_correct'])

        # 2. output_predict text with extra / missing spaces (Topic 1 Stage 4 Task 2)
        op_text_task = t1.stages.get(number=4).tasks.get(number=2)
        op_url = reverse('courses:submit_stage_task', args=[op_text_task.id])
        for ans in ('Привет,   Расул!', 'Привет,Расул!'):
            resp = self.client.post(op_url, data=json.dumps({'answer': ans}), content_type='application/json')
            self.assertTrue(resp.json()['is_correct'], f'Should accept space variant: {ans}')

        # Finish Topic 1 and Topic 2 Stages 1..2 to test Topic 2 Stage 2 & Stage 3 tasks
        for task in StageTask.objects.filter(stage__topic=t1, stage__number__gte=4):
            UserStageTaskProgress.objects.get_or_create(
                user=self.student, task=task, defaults={'is_completed': True, 'attempts': 1}
            )
        for hw in HomeworkTask.objects.filter(topic=t1):
            UserHomeworkTaskProgress.objects.create(user=self.student, task=hw, is_completed=True, attempts=1)
        for st_num in (1, 2):
            for task in t2.stages.get(number=st_num).tasks.all():
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)

        # 3. output_predict numeric boundary preservation (Topic 2 Stage 3 Task 6: "456 7")
        op_num_task = t2.stages.get(number=3).tasks.get(number=6)
        op_num_url = reverse('courses:submit_stage_task', args=[op_num_task.id])
        self.assertTrue(
            self.client.post(op_num_url, data=json.dumps({'answer': '456   7'}), content_type='application/json').json()['is_correct']
        )
        self.assertFalse(
            self.client.post(op_num_url, data=json.dumps({'answer': '45 67'}), content_type='application/json').json()['is_correct']
        )

        # 4. code task required_patterns with extra spaces (Topic 2 Stage 2 Task 10: type(naselenie))
        code_task = t2.stages.get(number=2).tasks.get(number=10)
        code_resp = self.client.post(
            reverse('courses:submit_stage_task', args=[code_task.id]),
            data=json.dumps({
                'code': 'naselenie = 1_200_000\nprint(naselenie)\nprint(type ( naselenie ))',
                'pyodide_passed': True,
            }),
            content_type='application/json',
        )
        self.assertTrue(code_resp.json()['is_correct'])

        # 5. Typographic punctuation & yo/ye normalization
        from courses.validators import _normalize_ignore_spaces

        self.assertEqual(
            _normalize_ignore_spaces('5,110 kún — 122,640 saat.'),
            _normalize_ignore_spaces('5,110 kún - 122,640 saat.'),
        )
        self.assertEqual(
            _normalize_ignore_spaces('O‘tkan kunlar'),
            _normalize_ignore_spaces("O'tkan kunlar"),
        )
        self.assertEqual(
            _normalize_ignore_spaces('«Каратал»'),
            _normalize_ignore_spaces('"Каратал"'),
        )
        self.assertEqual(
            _normalize_ignore_spaces('чётное'),
            _normalize_ignore_spaces('четное'),
        )
        self.assertNotEqual(
            _normalize_ignore_spaces('45 67'),
            _normalize_ignore_spaces('456 7'),
        )

    def test_load_topic_03_and_localized_variables(self):
        topic2_path = Path(settings.BASE_DIR) / 'data' / 'topics' / 'topic_02.json'
        topic3_path = Path(settings.BASE_DIR) / 'data' / 'topics' / 'topic_03.json'
        call_command('load_topic', str(topic2_path))
        call_command('load_topic', str(topic3_path))

        t1 = Topic.objects.get(number=1)
        t2 = Topic.objects.get(number=2)
        t3 = Topic.objects.get(number=3)
        self.assertEqual(t1.stages.count(), 7)
        self.assertEqual(t2.stages.count(), 6)
        self.assertEqual(t3.title_ru, 'Преобразование типов и предотвращение потери данных')
        self.assertEqual(t3.title_uz, "Tur o'zgartirish va ma'lumot yo'qolishining oldini olish")
        self.assertEqual(t3.title_kaa, 'Túr ózgertiw hám maǵlıwmat joǵalıwınıń aldın alıw')
        self.assertEqual(t3.stages.count(), 6)
        self.assertEqual(StageTask.objects.filter(stage__topic=t3).count(), 60)
        self.assertEqual(t3.homework_tasks.count(), 5)

        self.student.has_full_access = True
        self.student.save()
        for t in (t1, t2):
            for task in StageTask.objects.filter(stage__topic=t):
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)
            for hw in HomeworkTask.objects.filter(topic=t):
                UserHomeworkTaskProgress.objects.create(user=self.student, task=hw, is_completed=True, attempts=1)

        # Unlock Topic 3 Stage 5 by completing Stages 1..4 of Topic 3
        for st_num in range(1, 5):
            for task in t3.stages.get(number=st_num).tasks.all():
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)

        set_lang_url = reverse('set_language')
        stage5_url = reverse('courses:stage_detail', args=[3, 5])

        self.client.post(set_lang_url, {'lang': 'ru', 'next': stage5_url})
        resp_ru = self.client.get(stage5_url)
        self.assertEqual(resp_ru.status_code, 200)
        self.assertContains(resp_ru, 'zarplata = 1234567.891')
        self.assertNotContains(resp_ru, 'ortasha')

        self.client.post(set_lang_url, {'lang': 'uz', 'next': stage5_url})
        resp_uz = self.client.get(stage5_url)
        self.assertEqual(resp_uz.status_code, 200)
        self.assertContains(resp_uz, 'oylik = 1234567.891')
        self.assertNotContains(resp_uz, 'ortasha')

        self.client.post(set_lang_url, {'lang': 'kaa', 'next': stage5_url})
        resp_kaa = self.client.get(stage5_url)
        self.assertEqual(resp_kaa.status_code, 200)
        self.assertContains(resp_kaa, 'ayliq = 1234567.891')

    def test_load_topic_04_and_localized_variables(self):
        topic2_path = Path(settings.BASE_DIR) / 'data' / 'topics' / 'topic_02.json'
        topic3_path = Path(settings.BASE_DIR) / 'data' / 'topics' / 'topic_03.json'
        topic4_path = Path(settings.BASE_DIR) / 'data' / 'topics' / 'topic_04.json'
        call_command('load_topic', str(topic2_path))
        call_command('load_topic', str(topic3_path))
        call_command('load_topic', str(topic4_path))

        t1 = Topic.objects.get(number=1)
        t2 = Topic.objects.get(number=2)
        t3 = Topic.objects.get(number=3)
        t4 = Topic.objects.get(number=4)
        self.assertEqual(t1.stages.count(), 7)
        self.assertEqual(t2.stages.count(), 6)
        self.assertEqual(t3.stages.count(), 6)
        self.assertEqual(t4.title_ru, 'Работа со строками (string)')
        self.assertEqual(t4.title_uz, 'Matn (string) bilan ishlash')
        self.assertEqual(t4.title_kaa, 'Tekst (string) penen islesiw')
        self.assertEqual(t4.stages.count(), 8)
        self.assertEqual(StageTask.objects.filter(stage__topic=t4).count(), 80)
        self.assertEqual(t4.homework_tasks.count(), 5)

        self.student.has_full_access = True
        self.student.save()
        for t in (t1, t2, t3):
            for task in StageTask.objects.filter(stage__topic=t):
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)
            for hw in HomeworkTask.objects.filter(topic=t):
                UserHomeworkTaskProgress.objects.create(user=self.student, task=hw, is_completed=True, attempts=1)

        # Unlock Topic 4 Stage 3 by completing Stages 1..2 of Topic 4
        for st_num in range(1, 3):
            for task in t4.stages.get(number=st_num).tasks.all():
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)

        set_lang_url = reverse('set_language')
        stage3_url = reverse('courses:stage_detail', args=[4, 3])

        self.client.post(set_lang_url, {'lang': 'ru', 'next': stage3_url})
        resp_ru = self.client.get(stage3_url)
        self.assertEqual(resp_ru.status_code, 200)
        self.assertContains(resp_ru, 'skrytyy = nomer[:6] + &quot;*****&quot; + nomer[-2:]')
        self.assertNotContains(resp_ru, 'jasirin')

        self.client.post(set_lang_url, {'lang': 'uz', 'next': stage3_url})
        resp_uz = self.client.get(stage3_url)
        self.assertEqual(resp_uz.status_code, 200)
        self.assertContains(resp_uz, 'yashirin = raqam[:6] + &quot;*****&quot; + raqam[-2:]')
        self.assertNotContains(resp_uz, 'jasirin')

        self.client.post(set_lang_url, {'lang': 'kaa', 'next': stage3_url})
        resp_kaa = self.client.get(stage3_url)
        self.assertEqual(resp_kaa.status_code, 200)
        self.assertContains(resp_kaa, 'jasirin = nomer[:6] + &quot;*****&quot; + nomer[-2:]')

    def test_python_favicon_ustudy_header_and_qr_uz_ru_flags(self):
        dashboard_url = reverse('courses:dashboard')
        resp = self.client.get(dashboard_url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'img/python-logo.png')
        self.assertContains(resp, 'theme-toggle-btn')
        self.assertContains(resp, 'lang-dropdown')
        self.assertContains(resp, 'img/flags/kaa.svg')
        self.assertContains(resp, 'img/flags/uz.svg')
        self.assertContains(resp, 'img/flags/ru.svg')
        self.assertContains(resp, 'QR')
        self.assertContains(resp, 'UZ')
        self.assertContains(resp, 'RU')

        set_lang_url = reverse('set_language')
        self.client.post(set_lang_url, {'lang': 'kaa', 'next': dashboard_url})
        resp_qr = self.client.get(dashboard_url)
        self.assertContains(resp_qr, '<span class="lang-trigger-code">QR</span>', html=True)

        self.client.post(set_lang_url, {'lang': 'uz', 'next': dashboard_url})
        resp_uz = self.client.get(dashboard_url)
        self.assertContains(resp_uz, '<span class="lang-trigger-code">UZ</span>', html=True)

        self.client.post(set_lang_url, {'lang': 'ru', 'next': dashboard_url})
        resp_ru = self.client.get(dashboard_url)
        self.assertContains(resp_ru, '<span class="lang-trigger-code">RU</span>', html=True)

    def test_load_topic_05_and_localized_variables(self):
        for fname in ('topic_02.json', 'topic_03.json', 'topic_04.json', 'topic_05.json'):
            call_command('load_topic', str(Path(settings.BASE_DIR) / 'data' / 'topics' / fname))

        t1 = Topic.objects.get(number=1)
        t2 = Topic.objects.get(number=2)
        t3 = Topic.objects.get(number=3)
        t4 = Topic.objects.get(number=4)
        t5 = Topic.objects.get(number=5)
        self.assertEqual(t1.stages.count(), 7)
        self.assertEqual(t2.stages.count(), 6)
        self.assertEqual(t3.stages.count(), 6)
        self.assertEqual(t4.stages.count(), 8)
        self.assertEqual(t5.title_ru, 'Списки (list)')
        self.assertEqual(t5.title_uz, "Ro'yxatlar (list)")
        self.assertEqual(t5.title_kaa, 'Dizimler (list)')
        self.assertEqual(t5.stages.count(), 8)
        self.assertEqual(StageTask.objects.filter(stage__topic=t5).count(), 80)
        self.assertEqual(t5.homework_tasks.count(), 5)

        self.student.has_full_access = True
        self.student.save()
        for t in (t1, t2, t3, t4):
            for task in StageTask.objects.filter(stage__topic=t):
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)
            for hw in HomeworkTask.objects.filter(topic=t):
                UserHomeworkTaskProgress.objects.create(user=self.student, task=hw, is_completed=True, attempts=1)

        # Unlock Topic 5 Stage 3 by completing Stages 1..2 of Topic 5
        for st_num in range(1, 3):
            for task in t5.stages.get(number=st_num).tasks.all():
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)

        set_lang_url = reverse('set_language')
        stage3_url = reverse('courses:stage_detail', args=[5, 3])

        self.client.post(set_lang_url, {'lang': 'ru', 'next': stage3_url})
        resp_ru = self.client.get(stage3_url)
        self.assertEqual(resp_ru.status_code, 200)
        self.assertContains(resp_ru, 'pokupki = [&quot;хлеб&quot;, &quot;молоко&quot;]')
        self.assertNotContains(resp_ru, 'satip_aliw')

        self.client.post(set_lang_url, {'lang': 'uz', 'next': stage3_url})
        resp_uz = self.client.get(stage3_url)
        self.assertEqual(resp_uz.status_code, 200)
        self.assertContains(resp_uz, 'xaridlar = [&quot;non&quot;, &quot;sut&quot;]')
        self.assertNotContains(resp_uz, 'satip_aliw')

        self.client.post(set_lang_url, {'lang': 'kaa', 'next': stage3_url})
        resp_kaa = self.client.get(stage3_url)
        self.assertEqual(resp_kaa.status_code, 200)
        self.assertContains(resp_kaa, 'satip_aliw = [&quot;nan&quot;, &quot;sút&quot;]')

    def test_load_topic_06_and_07_and_localized_variables(self):
        for fname in (
            'topic_02.json',
            'topic_03.json',
            'topic_04.json',
            'topic_05.json',
            'topic_06.json',
            'topic_07.json',
        ):
            call_command('load_topic', str(Path(settings.BASE_DIR) / 'data' / 'topics' / fname))

        t1 = Topic.objects.get(number=1)
        t2 = Topic.objects.get(number=2)
        t3 = Topic.objects.get(number=3)
        t4 = Topic.objects.get(number=4)
        t5 = Topic.objects.get(number=5)
        t6 = Topic.objects.get(number=6)
        t7 = Topic.objects.get(number=7)
        self.assertEqual(t1.stages.count(), 7)
        self.assertEqual(t2.stages.count(), 6)
        self.assertEqual(t3.stages.count(), 6)
        self.assertEqual(t4.stages.count(), 8)
        self.assertEqual(t5.stages.count(), 8)

        self.assertEqual(t6.title_ru, 'Кортежи (tuple) и range')
        self.assertEqual(t6.title_uz, 'Kortejlar (tuple) va range')
        self.assertEqual(t6.title_kaa, 'Kortejler (tuple) hám range')
        self.assertEqual(t6.stages.count(), 6)
        self.assertEqual(StageTask.objects.filter(stage__topic=t6).count(), 60)
        self.assertEqual(t6.homework_tasks.count(), 5)

        self.assertEqual(t7.title_ru, 'Словари (dict)')
        self.assertEqual(t7.title_uz, "Lug'atlar (dict)")
        self.assertEqual(t7.title_kaa, 'Sózlikler (dict)')
        self.assertEqual(t7.stages.count(), 7)
        self.assertEqual(StageTask.objects.filter(stage__topic=t7).count(), 70)
        self.assertEqual(t7.homework_tasks.count(), 6)

        self.student.has_full_access = True
        self.student.save()
        for t in (t1, t2, t3, t4, t5):
            for task in StageTask.objects.filter(stage__topic=t):
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)
            for hw in HomeworkTask.objects.filter(topic=t):
                UserHomeworkTaskProgress.objects.create(user=self.student, task=hw, is_completed=True, attempts=1)

        # Unlock Topic 6 Stage 3 by completing Stages 1..2 of Topic 6
        for st_num in range(1, 3):
            for task in t6.stages.get(number=st_num).tasks.all():
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)

        set_lang_url = reverse('set_language')
        t6_stage3_url = reverse('courses:stage_detail', args=[6, 3])

        self.client.post(set_lang_url, {'lang': 'ru', 'next': t6_stage3_url})
        resp6_ru = self.client.get(t6_stage3_url)
        self.assertEqual(resp6_ru.status_code, 200)
        self.assertContains(resp6_ru, 'vremennyy = list(tsveta)')
        self.assertNotContains(resp6_ru, 'waqtinsha')

        self.client.post(set_lang_url, {'lang': 'uz', 'next': t6_stage3_url})
        resp6_uz = self.client.get(t6_stage3_url)
        self.assertEqual(resp6_uz.status_code, 200)
        self.assertContains(resp6_uz, 'vaqtincha = list(ranglar)')
        self.assertNotContains(resp6_uz, 'waqtinsha')

        self.client.post(set_lang_url, {'lang': 'kaa', 'next': t6_stage3_url})
        resp6_kaa = self.client.get(t6_stage3_url)
        self.assertEqual(resp6_kaa.status_code, 200)
        self.assertContains(resp6_kaa, 'waqtinsha = list(renler)')

        # Complete rest of Topic 6 + Topic 7 Stages 1..5 to unlock Topic 7 Stage 6
        for st_num in range(3, 7):
            for task in t6.stages.get(number=st_num).tasks.all():
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)
        for hw in HomeworkTask.objects.filter(topic=t6):
            UserHomeworkTaskProgress.objects.create(user=self.student, task=hw, is_completed=True, attempts=1)
        for st_num in range(1, 6):
            for task in t7.stages.get(number=st_num).tasks.all():
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)

        t7_stage6_url = reverse('courses:stage_detail', args=[7, 6])

        self.client.post(set_lang_url, {'lang': 'ru', 'next': t7_stage6_url})
        resp7_ru = self.client.get(t7_stage6_url)
        self.assertEqual(resp7_ru.status_code, 200)
        self.assertContains(resp7_ru, 'sklad = {&quot;яблоко&quot;: 50, &quot;хлеб&quot;: 30, &quot;молоко&quot;: 20}')
        self.assertNotContains(resp7_ru, 'sút')

        self.client.post(set_lang_url, {'lang': 'uz', 'next': t7_stage6_url})
        resp7_uz = self.client.get(t7_stage6_url)
        self.assertEqual(resp7_uz.status_code, 200)
        self.assertContains(resp7_uz, 'ombor = {&quot;olma&quot;: 50, &quot;non&quot;: 30, &quot;sut&quot;: 20}')
        self.assertNotContains(resp7_uz, 'sút')

        self.client.post(set_lang_url, {'lang': 'kaa', 'next': t7_stage6_url})
        resp7_kaa = self.client.get(t7_stage6_url)
        self.assertEqual(resp7_kaa.status_code, 200)
        self.assertContains(resp7_kaa, 'sklad = {&quot;alma&quot;: 50, &quot;nan&quot;: 30, &quot;sút&quot;: 20}')

    def test_load_topic_08_and_localized_variables(self):
        call_command('load_all_topics')

        t8 = Topic.objects.get(number=8)
        self.assertEqual(t8.title_ru, 'Множества (set) и сравнение типов коллекций')
        self.assertEqual(t8.title_uz, "To'plamlar (set) va kolleksiya turlarini taqqoslash")
        self.assertEqual(t8.title_kaa, 'Set (toplam) hám collection túrlerin salıstırıw')
        self.assertEqual(t8.stages.count(), 8)
        self.assertEqual(StageTask.objects.filter(stage__topic=t8).count(), 80)
        self.assertEqual(t8.homework_tasks.count(), 5)

        self.student.has_full_access = True
        self.student.save()
        for num in range(1, 8):
            t = Topic.objects.get(number=num)
            for task in StageTask.objects.filter(stage__topic=t):
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)
            for hw in HomeworkTask.objects.filter(topic=t):
                UserHomeworkTaskProgress.objects.create(user=self.student, task=hw, is_completed=True, attempts=1)

        # Unlock Topic 8 Stage 5 by completing Stages 1..4 of Topic 8
        for st_num in range(1, 5):
            for task in t8.stages.get(number=st_num).tasks.all():
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)

        set_lang_url = reverse('set_language')
        t8_stage5_url = reverse('courses:stage_detail', args=[8, 5])

        self.client.post(set_lang_url, {'lang': 'ru', 'next': t8_stage5_url})
        resp_ru = self.client.get(t8_stage5_url)
        self.assertEqual(resp_ru.status_code, 200)
        self.assertContains(resp_ru, 'На обоих курсах:')
        self.assertNotContains(resp_ru, 'Eki kursta da')

        self.client.post(set_lang_url, {'lang': 'uz', 'next': t8_stage5_url})
        resp_uz = self.client.get(t8_stage5_url)
        self.assertEqual(resp_uz.status_code, 200)
        self.assertContains(resp_uz, 'Ikkala kursda:')
        self.assertNotContains(resp_uz, 'Eki kursta da')

        self.client.post(set_lang_url, {'lang': 'kaa', 'next': t8_stage5_url})
        resp_kaa = self.client.get(t8_stage5_url)
        self.assertEqual(resp_kaa.status_code, 200)
        self.assertContains(resp_kaa, 'Eki kursta da oqıydı:')

    def test_topic_03_stage_3_task_10_accepts_inplace_increment_and_print_sum(self):
        from courses.validators import evaluate_task_submission

        call_command('load_topic', str(Path(settings.BASE_DIR) / 'data' / 'topics' / 'topic_03.json'))
        task10 = Topic.objects.get(number=3).stages.get(number=3).tasks.get(number=10)

        for lang, var_name in (('ru', 'rost'), ('uz', 'boy'), ('kaa', 'boy')):
            cfg = task10.get_correct_config(lang)
            variants = (
                f'{var_name} = float(input())\n{var_name} += 0.05\nprint({var_name})',
                f'{var_name} = float(input())\n{var_name} = {var_name} + 0.05\nprint({var_name})',
                f'{var_name} = float(input())\nprint({var_name} + 0.05)',
            )
            for code in variants:
                out_lines = []
                inputs = list(cfg['mock_inputs'])
                ns = {
                    '__input_calls__': 0,
                    'print': lambda *args: out_lines.append(' '.join(str(a) for a in args)),
                }

                def fake_input(_prompt='', _ns=ns, _inputs=inputs):
                    idx = _ns['__input_calls__']
                    _ns['__input_calls__'] += 1
                    return str(_inputs[idx])

                ns['input'] = fake_input
                exec(code, ns)
                self.assertEqual('\n'.join(out_lines), cfg['expected_output'])
                exec(cfg['test_code'], ns)
                self.assertTrue(
                    evaluate_task_submission(task10, {'code': code, 'pyodide_passed': True}, lang=lang)['is_correct']
                )

            # Wrong variable name should raise AssertionError with a descriptive message
            bad_ns = {'__input_calls__': 1}
            with self.assertRaises(AssertionError) as ctx:
                exec(cfg['test_code'], bad_ns)
            self.assertTrue(str(ctx.exception))

    def test_topic_03_hw3_and_input_conversion_accepts_both_inline_and_separate_cast(self):
        from courses.validators import _matches_required_pattern, evaluate_task_submission

        # Legacy wrapped regex patterns must also accept separate input() + float()/int() calls
        separate_sample = 'a = input()\nprint(float(a))'
        self.assertTrue(
            _matches_required_pattern(
                r'float\s*\(\s*input', separate_sample, separate_sample, separate_sample, separate_sample
            )
        )
        no_cast = 'a = input()\nprint(a)'
        self.assertFalse(
            _matches_required_pattern(r'float\s*\(\s*input', no_cast, no_cast, no_cast, no_cast)
        )

        call_command('load_topic', str(Path(settings.BASE_DIR) / 'data' / 'topics' / 'topic_01.json'))
        call_command('load_topic', str(Path(settings.BASE_DIR) / 'data' / 'topics' / 'topic_03.json'))

        def run_and_check(task, lang, code):
            cfg = task.get_correct_config(lang)
            out_lines = []
            inputs = list(cfg.get('mock_inputs', []))
            ns = {
                '__input_calls__': 0,
                'print': lambda *args: out_lines.append(' '.join(str(a) for a in args)),
            }

            def fake_input(_prompt='', _ns=ns, _inputs=inputs):
                idx = _ns['__input_calls__']
                _ns['__input_calls__'] += 1
                return str(_inputs[idx])

            ns['input'] = fake_input
            exec(code, ns)
            self.assertEqual('\n'.join(out_lines), cfg['expected_output'])
            if cfg.get('test_code'):
                exec(cfg['test_code'], ns)
            res = evaluate_task_submission(task, {'code': code, 'pyodide_passed': True}, lang=lang)
            self.assertTrue(res['is_correct'], msg=f'{task} ({lang}): {res}')

        # Topic 3 HW3 across all 3 languages: inline float(input()) vs separate float(var)
        hw3 = Topic.objects.get(number=3).homework_tasks.get(number=3)
        for lang, v_len, v_wid, v_area, label in (
            ('ru', 'dlina', 'shirina', 'ploshchad', 'Площадь'),
            ('uz', 'uzunlik', 'eni', 'maydon', 'Maydoni'),
            ('kaa', 'uzinliq', 'eni', 'maydan', 'Maydanı'),
        ):
            inline_code = (
                '# Строки из input() нельзя умножать\n'
                f'{v_len} = float(input("1: "))\n'
                f'{v_wid} = float(input("2: "))\n'
                f'{v_area} = {v_len} * {v_wid}\n'
                f'print("{label}: " + f"{{{v_area}:.2f}}" + (" м2" if "{lang}" == "ru" else " m2"))'
            )
            separate_code = (
                '# Строки из input() переводим через float()\n'
                f'{v_len} = input("1: ")\n'
                f'{v_wid} = input("2: ")\n'
                f'{v_area} = float({v_len}) * float({v_wid})\n'
                f'print("{label}: " + f"{{{v_area}:.2f}}" + (" м2" if "{lang}" == "ru" else " m2"))'
            )
            run_and_check(hw3, lang, inline_code)
            run_and_check(hw3, lang, separate_code)

        # Negative checks on HW3: missing comment '#' or missing float()
        no_comment = (
            'dlina = input("1: ")\nshirina = input("2: ")\n'
            'ploshchad = float(dlina) * float(shirina)\n'
            'print(f"Площадь: {ploshchad:.2f} м2")'
        )
        self.assertFalse(evaluate_task_submission(hw3, {'code': no_comment, 'pyodide_passed': True}, lang='ru')['is_correct'])
        no_float = '# comment\ndlina = 4.5\nshirina = 3.2\nprint(f"Площадь: {dlina * shirina:.2f} м2")'
        self.assertFalse(evaluate_task_submission(hw3, {'code': no_float, 'pyodide_passed': True}, lang='ru')['is_correct'])

        # Topic 3 Stage 1 Task 10: inline vs separate int()
        t3_s1_t10 = Topic.objects.get(number=3).stages.get(number=1).tasks.get(number=10)
        for lang, v1, v2 in (('ru', 'pervoe', 'vtoroe'), ('uz', 'birinchi', 'ikkinchi'), ('kaa', 'birinshi', 'ekinshi')):
            run_and_check(t3_s1_t10, lang, f'{v1} = int(input())\n{v2} = int(input())\nprint({v1} + {v2})')
            run_and_check(t3_s1_t10, lang, f'{v1} = input()\n{v2} = input()\nprint(int({v1}) + int({v2}))')

        # Topic 3 Stage 3 Task 10: separate float(rost) after input()
        t3_s3_t10 = Topic.objects.get(number=3).stages.get(number=3).tasks.get(number=10)
        for lang, var_name in (('ru', 'rost'), ('uz', 'boy'), ('kaa', 'boy')):
            run_and_check(t3_s3_t10, lang, f'{var_name} = input()\nprint(float({var_name}) + 0.05)')

        # Topic 3 HW1: inline vs separate float()
        t3_hw1 = Topic.objects.get(number=3).homework_tasks.get(number=1)
        for lang, labels in (
            ('ru', ('Сумма', 'Разность', 'Произведение', 'Частное')),
            ('uz', ("Yig'indi", 'Ayirma', "Ko'paytma", "Bo'linma")),
            ('kaa', ('Qosındı', 'Ayırma', 'Kóbeyme', 'Bólindi')),
        ):
            sep_hw1 = (
                'a = input()\nb = input()\n'
                f'print(f"{labels[0]}: {{float(a) + float(b)}}")\n'
                f'print(f"{labels[1]}: {{float(a) - float(b)}}")\n'
                f'print(f"{labels[2]}: {{float(a) * float(b)}}")\n'
                f'print(f"{labels[3]}: {{float(a) / float(b):.2f}}")'
            )
            run_and_check(t3_hw1, lang, sep_hw1)

        # Topic 1 HW5: inline vs separate int()
        t1_hw5 = Topic.objects.get(number=1).homework_tasks.get(number=5)
        run_and_check(
            t1_hw5,
            'ru',
            '# Раздельный int()\n'
            'imya = input()\ngod_rozhdeniya = input()\n'
            'vozrast = 2026 - int(god_rozhdeniya)\n'
            'dni = vozrast * 365\nchasy = dni * 24\n'
            'print(f"{imya}, вам {vozrast} лет.")\n'
            'print(f"{dni:,} дней - {chasy:,} часов.")',
        )

    def test_topic_04_stage_6_task_10_kaa_expected_matches_test_code(self):
        from courses.validators import evaluate_task_submission

        call_command('load_topic', str(Path(settings.BASE_DIR) / 'data' / 'topics' / 'topic_04.json'))
        task10 = Topic.objects.get(number=4).stages.get(number=6).tasks.get(number=10)
        cfg = task10.get_correct_config('kaa')
        code = (
            'tekst = "Python ańsat, Python kúshli"\n'
            'print(tekst.count("Python"))\n'
            'print(tekst.replace("Python", "Code", 1))'
        )
        out_lines = []
        ns = {
            'print': lambda *args: out_lines.append(' '.join(str(a) for a in args)),
        }
        exec(code, ns)
        stdout_str = '\n'.join(out_lines)
        self.assertEqual(stdout_str, cfg['expected_output'])
        ns['__stdout__'] = stdout_str
        exec(cfg['test_code'], ns)
        self.assertTrue(
            evaluate_task_submission(task10, {'code': code, 'pyodide_passed': True}, lang='kaa')['is_correct']
        )

    def test_load_topic_09_and_localized_variables(self):
        call_command('load_all_topics')

        t9 = Topic.objects.get(number=9)
        self.assertEqual(t9.title_ru, 'Язык условий: True, False и логические операторы')
        self.assertEqual(t9.title_uz, 'Shartlar tili: True, False va mantiqiy operatorlar')
        self.assertEqual(t9.title_kaa, 'Shártler tili: True, False hám logikalıq operatorlar')
        self.assertEqual(t9.stages.count(), 6)
        self.assertEqual(StageTask.objects.filter(stage__topic=t9).count(), 60)
        self.assertEqual(t9.homework_tasks.count(), 5)

        self.student.has_full_access = True
        self.student.save()
        for num in range(1, 9):
            t = Topic.objects.get(number=num)
            for task in StageTask.objects.filter(stage__topic=t):
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)
            for hw in HomeworkTask.objects.filter(topic=t):
                UserHomeworkTaskProgress.objects.create(user=self.student, task=hw, is_completed=True, attempts=1)

        # Unlock Topic 9 Stage 4 by completing Stages 1..3 of Topic 9
        for st_num in range(1, 4):
            for task in t9.stages.get(number=st_num).tasks.all():
                UserStageTaskProgress.objects.create(user=self.student, task=task, is_completed=True, attempts=1)

        set_lang_url = reverse('set_language')
        t9_stage4_url = reverse('courses:stage_detail', args=[9, 4])

        self.client.post(set_lang_url, {'lang': 'ru', 'next': t9_stage4_url})
        resp_ru = self.client.get(t9_stage4_url)
        self.assertEqual(resp_ru.status_code, 200)
        self.assertContains(resp_ru, 'vyhodnoy = False')
        self.assertNotContains(resp_ru, 'jawin')

        self.client.post(set_lang_url, {'lang': 'uz', 'next': t9_stage4_url})
        resp_uz = self.client.get(t9_stage4_url)
        self.assertEqual(resp_uz.status_code, 200)
        self.assertContains(resp_uz, 'nafaqaxor = True')
        self.assertNotContains(resp_uz, 'jawin')

        self.client.post(set_lang_url, {'lang': 'kaa', 'next': t9_stage4_url})
        resp_kaa = self.client.get(t9_stage4_url)
        self.assertEqual(resp_kaa.status_code, 200)
        self.assertContains(resp_kaa, 'dem_alis = False')

    def test_load_topic_10_and_flexible_alternative_solutions(self):
        from courses.validators import _soft_normalize, evaluate_task_submission
        from courses.views import _serialize_task_for_template

        call_command('load_all_topics')

        t10 = Topic.objects.get(number=10)
        self.assertEqual(t10.title_ru, 'Условные операторы if и else')
        self.assertEqual(t10.title_uz, 'if va else shart operatorlari')
        self.assertEqual(t10.title_kaa, 'if hám else shárt operatorları')
        self.assertEqual(t10.stages.count(), 6)
        self.assertEqual(StageTask.objects.filter(stage__topic=t10).count(), 60)
        self.assertEqual(t10.homework_tasks.count(), 5)

        # Verify soft normalization tolerates quote style, trailing punctuation & KAA diacritics
        # while keeping digits and distinct words separate.
        self.assertEqual(_soft_normalize('"Фрукт"'), _soft_normalize("'Фрукт'"))
        self.assertEqual(_soft_normalize('("A", "X", "C")'), _soft_normalize("('A', 'X', 'C')"))
        self.assertEqual(_soft_normalize('Привет, Расул'), _soft_normalize('Привет, Расул!'))
        self.assertEqual(
            _soft_normalize('Qaldiq: 15000', case_sensitive=False),
            _soft_normalize('Qaldıq: 15000', case_sensitive=False),
        )
        self.assertNotEqual(_soft_normalize('45 67'), _soft_normalize('456 7'))

        # Verify Topic 1 Stage 1 Task 6 fill_blank accepts single quotes as well as double quotes
        fill_quotes_task = Topic.objects.get(number=1).stages.get(number=1).tasks.get(number=6)
        self.assertTrue(
            evaluate_task_submission(fill_quotes_task, {'blanks': ['=', "'Фрукт'"]}, lang='ru')['is_correct']
        )

        # Verify worker JS and serialized task payload include multi-case & multi-output support
        worker_js = (Path(settings.BASE_DIR) / 'static' / 'js' / 'pyodide-worker.js').read_text(encoding='utf-8')
        self.assertIn('outputsMatch', worker_js)
        self.assertIn('softNormalizeOutput', worker_js)
        self.assertIn('foldSoftChars', worker_js)
        self.assertIn('test_cases', worker_js)

        def run_case(code, mock_inputs, expected_outputs, test_code='', case_sensitive=True):
            out_lines = []
            inputs = list(mock_inputs or [])
            ns = {
                '__input_calls__': 0,
                'print': lambda *args: out_lines.append(' '.join(str(a) for a in args)),
            }

            def fake_input(_prompt='', _ns=ns, _inputs=inputs):
                idx = _ns['__input_calls__']
                _ns['__input_calls__'] += 1
                return str(_inputs[idx]) if idx < len(_inputs) else ''

            ns['input'] = fake_input
            exec(code, ns)
            actual = '\n'.join(out_lines)
            actual_soft = _soft_normalize(actual, strip_lines=True, case_sensitive=case_sensitive)
            expected_softs = [
                _soft_normalize(str(e), strip_lines=True, case_sensitive=case_sensitive)
                for e in expected_outputs
            ]
            self.assertIn(actual_soft, expected_softs, msg=f'Actual={actual!r} not in {expected_outputs!r}')
            if test_code:
                exec(test_code, ns)

        def verify_topic10_task_variants(task, lang, variants):
            cfg = task.get_correct_config(lang)
            primary_expected = cfg.get('expected_outputs') or ([cfg['expected_output']] if 'expected_output' in cfg else [])
            case_sensitive = cfg.get('case_sensitive', True)
            for code in variants:
                run_case(code, cfg.get('mock_inputs', []), primary_expected, cfg.get('test_code', ''), case_sensitive)
                for tc in cfg.get('test_cases', []):
                    tc_expected = tc.get('expected_outputs') or [tc['expected_output']]
                    run_case(
                        code,
                        tc.get('mock_inputs', []),
                        tc_expected,
                        tc.get('test_code', ''),
                        tc.get('case_sensitive', case_sensitive),
                    )
                res = evaluate_task_submission(task, {'code': code, 'pyodide_passed': True}, lang=lang)
                self.assertTrue(res['is_correct'], msg=f'{task} ({lang}) failed: {res}')

        # Stage 2 Task 10 (even/odd): reversed branch order, custom variable names, short vs full output, lowercase
        t10_s2_t10 = t10.stages.get(number=2).tasks.get(number=10)
        verify_topic10_task_variants(
            t10_s2_t10,
            'ru',
            [
                'n = int(input())\nif n % 2 == 0:\n    print("Чётное число")\nelse:\n    print("Нечётное число")',
                'chislo = input()\nif int(chislo) % 2 != 0:\n    print("нечетное!")\nelse:\n    print("четное")',
            ],
        )
        verify_topic10_task_variants(
            t10_s2_t10,
            'kaa',
            [
                'x = int(input())\nif not (x % 2):\n    print("Jup san")\nelse:\n    print("Taq san")',
            ],
        )

        # Stage 4 Task 7 & Task 9 (Truthy/Falsy fill_blank alternatives + code alternatives)
        t10_s4_t7 = t10.stages.get(number=4).tasks.get(number=7)
        for ans in ('imya', 'bool(imya)', 'imya != ""', "imya != ''", 'len(imya) > 0'):
            self.assertTrue(evaluate_task_submission(t10_s4_t7, {'answer': ans}, lang='ru')['is_correct'])

        t10_s4_t9 = t10.stages.get(number=4).tasks.get(number=9)
        verify_topic10_task_variants(
            t10_s4_t9,
            'ru',
            [
                'name = input().strip()\nif name:\n    print(f"Привет, {name}!")\nelse:\n    print("Имя не введено")',
                'user = input().strip()\nif len(user) == 0:\n    print("пустое имя")\nelse:\n    print(f"Привет, {user}")',
            ],
        )

        # Stage 5 Task 10 (Wi-Fi): nested if vs early != branch, KAA without diacritics
        t10_s5_t10 = t10.stages.get(number=5).tasks.get(number=10)
        serialized_wifi = _serialize_task_for_template(t10_s5_t10, None, 'kaa')
        self.assertEqual(len(serialized_wifi['client_test_config']['test_cases']), 2)
        verify_topic10_task_variants(
            t10_s5_t10,
            'kaa',
            [
                'p = input()\nif p == "wifi2026":\n    gb = int(input())\n    if gb > 0:\n        print("Internetke qosıldıńız")\n    else:\n        print("Trafik tawsıldı")\nelse:\n    print("Parol qáte")',
                'pw = input()\ngb = int(input())\nif pw != "wifi2026":\n    print("Parol qate")\nelse:\n    if gb > 0:\n        print("Internetke qosildiniz")\n    else:\n        print("Trafik tawsildi")',
            ],
        )

        # Stage 6 Task 9 (Store discount): comma-formatted vs plain numbers, // 10 vs * 10 // 100
        t10_s6_t9 = t10.stages.get(number=6).tasks.get(number=9)
        verify_topic10_task_variants(
            t10_s6_t9,
            'ru',
            [
                's = int(input())\nif s >= 500000:\n    d = s * 10 // 100\n    print(f"Вам скидка 10%: {d:,} сум")\nelse:\n    d = 0\n    print(f"Для скидки купите ещё на {500000 - s:,} сум")\nprint(f"К оплате: {s - d:,} сум")',
                'total = int(input())\nif total < 500000:\n    print(f"не хватает: {500000 - total} сум")\n    print(f"к оплате: {total} сум")\nelse:\n    sk = total // 10\n    print(f"скидка: {sk} сум")\n    print(f"к оплате: {total - sk} сум")',
            ],
        )

        # Homework 1..5 in Topic 10: alternative valid solutions & KAA diacritic tolerance
        verify_topic10_task_variants(
            t10.homework_tasks.get(number=1),
            'kaa',
            [
                'z = int(input())\nif z >= 20:\n    print("Zaryad jetkilikli")\nelse:\n    print("Zaryadqa qoyin!")\nprint(f"Zaryad: {z}%")',
            ],
        )
        verify_topic10_task_variants(
            t10.homework_tasks.get(number=2),
            'ru',
            [
                'name = input()\nb = int(input())\nif b >= 56:\n    print(f"{name}, вы сдали экзамен!")\nelse:\n    print(f"{name}, не хватило {56 - b} баллов")',
            ],
        )
        verify_topic10_task_variants(
            t10.homework_tasks.get(number=3),
            'uz',
            [
                'sklad = {"olma": 50, "non": 0, "sut": 12}\nm = input()\nif m not in sklad:\n    print("Bunday mahsulot yo\'q")\nelse:\n    if sklad[m] == 0:\n        print("Mahsulot tugagan")\n    else:\n        print(f"Omborda {sklad[m]} dona bor")',
            ],
        )
        verify_topic10_task_variants(
            t10.homework_tasks.get(number=4),
            'ru',
            [
                '# Исправил int() и отступ print()\nvozrast = int(input("Ваш возраст: "))\nif vozrast >= 18:\n    print("Вы совершеннолетний")\n    print("Можно голосовать на выборах")\nelse:\n    print("Вы ещё несовершеннолетний")',
                '# Ввод преобразован ниже\nage = input()\nif 18 <= int(age):\n    print("Вы совершеннолетний")\n    print("Можно голосовать на выборах")\nelse:\n    print("Вы еще несовершеннолетний")',
            ],
        )
        verify_topic10_task_variants(
            t10.homework_tasks.get(number=5),
            'ru',
            [
                'balans = 500000\nname = input().strip()\nif not name:\n    print("Укажите получателя")\nelse:\n    amt = int(input())\n    if amt > 0 and amt <= balans:\n        kom = amt * 2 // 100 if amt > 100000 else 0\n        print(f"Перевод выполнен. Комиссия: {kom}")\n    else:\n        print("Неверная сумма")',
            ],
        )

        # Unlock Topic 10 and confirm localized Stage 2 renders for RU, UZ, KAA
        self.student.has_full_access = True
        self.student.save()
        for num in range(1, 10):
            t = Topic.objects.get(number=num)
            for task in StageTask.objects.filter(stage__topic=t):
                UserStageTaskProgress.objects.get_or_create(
                    user=self.student, task=task, defaults={'is_completed': True, 'attempts': 1}
                )
            for hw in HomeworkTask.objects.filter(topic=t):
                UserHomeworkTaskProgress.objects.get_or_create(
                    user=self.student, task=hw, defaults={'is_completed': True, 'attempts': 1}
                )

        set_lang_url = reverse('set_language')
        t10_stage1_url = reverse('courses:stage_detail', args=[10, 1])
        self.client.post(set_lang_url, {'lang': 'ru', 'next': t10_stage1_url})
        self.assertEqual(self.client.get(t10_stage1_url).status_code, 200)
        self.client.post(set_lang_url, {'lang': 'uz', 'next': t10_stage1_url})
        self.assertEqual(self.client.get(t10_stage1_url).status_code, 200)
        self.client.post(set_lang_url, {'lang': 'kaa', 'next': t10_stage1_url})
        self.assertContains(self.client.get(t10_stage1_url), 'Tólem ótti')

    def test_load_topic_11_and_diverse_alternative_solutions(self):
        from courses.validators import _SOFT_CHAR_TRANS, _normalize_yo, _soft_normalize, evaluate_task_submission

        call_command('load_all_topics')

        t11 = Topic.objects.get(number=11)
        self.assertEqual(t11.title_ru, 'Оператор elif и многоветвевые условия')
        self.assertEqual(t11.title_uz, "elif va ko'p tarmoqli shartlar")
        self.assertEqual(t11.title_kaa, 'elif hám kóp tarmaqlı shártler')
        self.assertEqual(t11.stages.count(), 6)
        self.assertEqual(StageTask.objects.filter(stage__topic=t11).count(), 60)
        self.assertEqual(t11.homework_tasks.count(), 5)

        worker_js = (Path(settings.BASE_DIR) / 'static' / 'js' / 'pyodide-worker.js').read_text(encoding='utf-8')
        self.assertIn('runCaseWithInputFallback', worker_js)

        def _exec_single(code, mock_inputs, expected_outputs, test_code='', case_sensitive=True):
            out_lines = []
            inputs = list(mock_inputs or [])
            ns = {
                '__input_calls__': 0,
                'print': lambda *args: out_lines.append(' '.join(str(a) for a in args)),
            }

            def fake_input(_prompt='', _ns=ns, _inputs=inputs):
                idx = _ns['__input_calls__']
                _ns['__input_calls__'] += 1
                return str(_inputs[idx]) if idx < len(_inputs) else ''

            ns['input'] = fake_input
            exec(code, ns)
            actual = '\n'.join(out_lines)
            ns['__stdout__'] = _normalize_yo(actual)
            if expected_outputs:
                actual_soft = _soft_normalize(actual, strip_lines=True, case_sensitive=case_sensitive)
                expected_softs = [
                    _soft_normalize(str(e), strip_lines=True, case_sensitive=case_sensitive)
                    for e in expected_outputs
                ]
                self.assertIn(actual_soft, expected_softs, msg=f'Actual={actual!r} not in {expected_outputs!r}')
            if test_code:
                exec(_normalize_yo(test_code), ns)

        def run_case(code, mock_inputs, expected_outputs, test_code='', case_sensitive=True):
            try:
                _exec_single(code, mock_inputs, expected_outputs, test_code, case_sensitive)
            except AssertionError:
                folded = [_normalize_yo(str(x)).translate(_SOFT_CHAR_TRANS) for x in (mock_inputs or [])]
                if folded != [str(x) for x in (mock_inputs or [])]:
                    _exec_single(code, folded, expected_outputs, test_code, case_sensitive)
                else:
                    raise

        def verify_variants(task, lang, variants):
            cfg = task.get_correct_config(lang)
            primary_expected = cfg.get('expected_outputs') or ([cfg['expected_output']] if cfg.get('expected_output') is not None else [])
            case_sensitive = cfg.get('case_sensitive', True)
            for code in variants:
                run_case(code, cfg.get('mock_inputs', []), primary_expected, cfg.get('test_code', ''), case_sensitive)
                for tc in cfg.get('test_cases', []):
                    tc_expected = tc.get('expected_outputs') or ([tc['expected_output']] if tc.get('expected_output') is not None else [])
                    run_case(
                        code,
                        tc.get('mock_inputs', []),
                        tc_expected,
                        tc.get('test_code', ''),
                        tc.get('case_sensitive', case_sensitive),
                    )
                res = evaluate_task_submission(task, {'code': code, 'pyodide_passed': True}, lang=lang)
                self.assertTrue(res['is_correct'], msg=f'{task} ({lang}) failed: {res}')

        # Stage 1 Task 9 (Traffic light): works with both ё and е in student code
        verify_variants(
            t11.stages.get(number=1).tasks.get(number=9),
            'ru',
            [
                'c = input()\nif c == "зелёный":\n    print("Можно ехать")\nelif c == "жёлтый":\n    print("Приготовьтесь")\nelif c == "красный":\n    print("Стоп")\nelse:\n    print("Светофор не работает")',
                'color = input().lower().strip()\nif color == "зеленый":\n    print("Вперёд")\nelif color == "желтый":\n    print("Внимание")\nelif color == "красный":\n    print("Стой")\nelse:\n    print("Ошибка")',
            ],
        )

        # Stage 2 Task 8 (fill_blank) accepts multiple equivalent range notations
        s2_t8 = t11.stages.get(number=2).tasks.get(number=8)
        for ans in ('t <= 14', 't < 15', '0 <= t <= 14', 't >= 0 and t <= 14'):
            self.assertTrue(evaluate_task_submission(s2_t8, {'answer': ans}, lang='ru')['is_correct'])

        # Stage 2 Task 10 (Weather clothing): ascending, descending, and chained ranges
        verify_variants(
            t11.stages.get(number=2).tasks.get(number=10),
            'ru',
            [
                't = int(input())\nif t < 0:\n    print("Наденьте тёплую куртку и перчатки")\nelif t <= 14:\n    print("Наденьте куртку")\nelif t <= 24:\n    print("Достаточно лёгкой одежды")\nelse:\n    print("Наденьте футболку, возьмите воду")',
                'temp = float(input())\nif temp >= 25:\n    print("Футболка и вода")\nelif 15 <= temp <= 24:\n    print("Лёгкая одежда")\nelif 0 <= temp <= 14:\n    print("Куртка")\nelse:\n    print("Зимняя куртка и перчатки")',
            ],
        )

        # Stage 3 Task 9 (2 independent promos): separate ifs pass across RU/UZ/KAA; elif fails!
        s3_t9 = t11.stages.get(number=3).tasks.get(number=9)
        verify_variants(
            s3_t9,
            'ru',
            ['s = int(input())\nk = input()\nif s >= 200000:\n    print("Подарок: шоколад")\nif k == "да":\n    print("Бонус 2%")'],
        )
        verify_variants(
            s3_t9,
            'uz',
            ['s = int(input())\nk = input()\nif s >= 200000:\n    print("Sovg\'a: shokolad")\nif k == "ha":\n    print("Bonus 2%")'],
        )
        verify_variants(
            s3_t9,
            'kaa',
            ['s = int(input())\nk = input()\nif s >= 200000:\n    print("Sawǵa: shokolad")\nif k == "awa":\n    print("Bonus 2%")'],
        )
        buggy_promo = 's = int(input())\nk = input()\nif s >= 200000:\n    print("Подарок: шоколад")\nelif k == "да":\n    print("Бонус 2%")'
        with self.assertRaises(AssertionError):
            verify_variants(s3_t9, 'ru', [buggy_promo])

        # Stage 3 Task 10 (Taxi): // 100 with comma vs * 1.2 plain
        verify_variants(
            t11.stages.get(number=3).tasks.get(number=10),
            'ru',
            [
                'km = int(input())\nh = int(input())\nif km <= 3:\n    p = 10000\nelif km <= 10:\n    p = 10000 + (km - 3) * 2500\nelse:\n    p = 27500 + (km - 10) * 2000\nif h >= 22 or h < 6:\n    print("Ночной тариф действует")\n    p = p * 120 // 100\nprint(f"К оплате: {p:,} сум")',
                'd = float(input())\nt = int(input())\nif d > 10:\n    cost = 27500 + (d - 10) * 2000\nelif d > 3:\n    cost = 10000 + (d - 3) * 2500\nelse:\n    cost = 10000\nif t >= 22 or t < 6:\n    print("Ночной тариф +20%")\n    cost = int(cost * 1.2)\nprint(cost)',
            ],
        )

        # Stage 4 Task 9 & 10 (Ternary operator): both directions accepted
        verify_variants(
            t11.stages.get(number=4).tasks.get(number=9),
            'kaa',
            [
                'zaryad = 14\nxabar = "Zaryadqa qoyıń" if zaryad < 20 else "Zaryad jetkilikli"\nprint(xabar)',
                'zaryad = 14\nmsg = "Zaryad jetkilikli" if zaryad >= 20 else "Zaryadqa qoyin"\nprint(msg)',
            ],
        )
        verify_variants(
            t11.stages.get(number=4).tasks.get(number=10),
            'ru',
            [
                's = int(input())\nd = 0 if s >= 200000 else 15000\nprint(f"Доставка: {d:,} сум")',
                's = int(input())\nprint(15000 if s < 200000 else 0)',
            ],
        )

        # Stage 5 Task 9 & 10 (Pythonic simplification): rejects == True / == False and forbids if on T10
        s5_t9 = t11.stages.get(number=5).tasks.get(number=9)
        self.assertFalse(
            evaluate_task_submission(
                s5_t9,
                {'code': 'b = input() == "да"\nif b == True:\n    print("Проходите")', 'pyodide_passed': True},
                lang='ru',
            )['is_correct']
        )
        verify_variants(
            s5_t9,
            'ru',
            [
                'b = input() == "да"\nif b:\n    print("Проходите")\nelse:\n    print("Купите билет")',
                'b = input() == "да"\nif b:\n    print("Проходите")\nif not b:\n    print("Купите билет")',
            ],
        )
        s5_t10 = t11.stages.get(number=5).tasks.get(number=10)
        self.assertFalse(
            evaluate_task_submission(
                s5_t10,
                {'code': 'n = int(input())\nif n > 0:\n    print(True)', 'pyodide_passed': True},
                lang='ru',
            )['is_correct']
        )
        verify_variants(s5_t10, 'ru', ['n = int(input())\nprint(n % 2 == 0)\nprint(n > 0)'])

        # Stage 6 Task 9 (Cinema): all 4 test cases including child on Wednesday
        verify_variants(
            t11.stages.get(number=6).tasks.get(number=9),
            'kaa',
            [
                'jas = int(input())\nkun = int(input())\nif jas < 7:\n    baha = 0\nelif jas < 18:\n    baha = 15000\nelse:\n    baha = 30000\nif kun == 3 and baha > 0:\n    baha //= 2\n    print("Sárshembi: 50% arzan!")\nif baha == 0:\n    print("Siz ushın kiriw biypul")\nelse:\n    print(f"Bilet bahası: {baha:,} som")',
            ],
        )

        # Homework 1 (Grades 0..100): top-down AND bottom-up pass; wrong order fails!
        hw1 = t11.homework_tasks.get(number=1)
        verify_variants(
            hw1,
            'ru',
            [
                'b = int(input())\nif b < 0 or b > 100:\n    print("Балл должен быть от 0 до 100")\nelif b >= 86:\n    print("Ваша оценка: 5")\nelif b >= 71:\n    print("Ваша оценка: 4")\nelif b >= 56:\n    print("Ваша оценка: 3")\nelse:\n    print("Ваша оценка: 2")',
                'x = int(input())\nif not (0 <= x <= 100):\n    print("Ошибка диапазона 0-100")\nelif x <= 55:\n    print(2)\nelif x <= 70:\n    print(3)\nelif x <= 85:\n    print(4)\nelse:\n    print(5)',
            ],
        )
        with self.assertRaises(AssertionError):
            verify_variants(
                hw1,
                'ru',
                ['b = int(input())\nif b < 0 or b > 100:\n    print("0..100")\nelif b >= 56:\n    print(3)\nelif b >= 71:\n    print(4)\nelif b >= 86:\n    print(5)\nelse:\n    print(2)'],
            )

        # Homework 2 (Mobile tariff): ascending AND descending pass; buggy separate ifs fail!
        hw2 = t11.homework_tasks.get(number=2)
        verify_variants(
            hw2,
            'ru',
            [
                'gb = int(input())\nif gb <= 5:\n    print("Тариф Mini: 39,000 сум")\nelif gb <= 20:\n    print("Вам подходит тариф Standart: 69,000 сум")\nelif gb <= 50:\n    print("Тариф Pro: 99,000 сум")\nelse:\n    print("Тариф Безлимит: 149,000 сум")',
                'g = float(input())\nif g > 50:\n    print("Limitsiz - 149000")\nelif g > 20:\n    print("Pro - 99000")\nelif g > 5:\n    print("Standart - 69000")\nelse:\n    print("Mini - 39000")',
            ],
        )
        with self.assertRaises(AssertionError):
            verify_variants(
                hw2,
                'ru',
                ['gb = int(input())\nif gb <= 5:\n    print("Mini 39000")\nif gb <= 20:\n    print("Standart 69000")\nelif gb <= 50:\n    print("Pro 99000")\nelse:\n    print("Безлимит 149000")'],
            )

        # Homework 3 (Season): in-list, or-chain, and range conditions all pass!
        hw3 = t11.homework_tasks.get(number=3)
        verify_variants(
            hw3,
            'ru',
            [
                'm = int(input())\nif m == 12 or m == 1 or m == 2:\n    print("Зима")\nelif 3 <= m <= 5:\n    print("Весна")\nelif m in (6, 7, 8):\n    print("Лето")\nelif m in {9, 10, 11}:\n    print("Осень")\nelse:\n    print("Такого месяца нет")',
            ],
        )
        verify_variants(
            hw3,
            'kaa',
            [
                'ay = int(input())\nif ay in [12, 1, 2]:\n    print("Qıs")\nelif ay in [3, 4, 5]:\n    print("Báhár")\nelif ay in [6, 7, 8]:\n    print("Jaz")\nelif ay in [9, 10, 11]:\n    print("Gúz")\nelse:\n    print("Bunday ay joq")',
            ],
        )

        # Homework 4 (Max of 3 without max()): if-elif-else with and + running max pass; max() rejected!
        hw4 = t11.homework_tasks.get(number=4)
        self.assertFalse(
            evaluate_task_submission(
                hw4,
                {'code': 'a = int(input())\nb = int(input())\nc = int(input())\nif True:\n    print(max(a, b, c))', 'pyodide_passed': True},
                lang='ru',
            )['is_correct']
        )
        verify_variants(
            hw4,
            'ru',
            [
                'a = int(input())\nb = int(input())\nc = int(input())\nif a >= b and a >= c:\n    print("Наибольшее:", a)\nelif b >= a and b >= c:\n    print("Наибольшее:", b)\nelse:\n    print("Наибольшее:", c)',
                'x = float(input())\ny = float(input())\nz = float(input())\nm = x\nif y > m:\n    m = y\nif z > m:\n    m = z\nprint(m)',
            ],
        )

        # Homework 5 (Smart delivery & status): RU and KAA without diacritics
        verify_variants(
            t11.homework_tasks.get(number=5),
            'kaa',
            [
                's = int(input())\nt = input()\nif s >= 300000:\n    d = 0\nelif s >= 100000:\n    d = 15000\nelse:\n    d = 30000\nif t == "ekspress":\n    d += 20000\ntotal = s + d\nst = "VIP" if total >= 300000 else "Standart"\nprint(f"{total:,} {st}")',
            ],
        )

        # Unlock Topic 11 and render Stage 1 across RU, UZ, KAA
        self.student.has_full_access = True
        self.student.save()
        for num in range(1, 11):
            t = Topic.objects.get(number=num)
            for task in StageTask.objects.filter(stage__topic=t):
                UserStageTaskProgress.objects.get_or_create(
                    user=self.student, task=task, defaults={'is_completed': True, 'attempts': 1}
                )
            for hw in HomeworkTask.objects.filter(topic=t):
                UserHomeworkTaskProgress.objects.get_or_create(
                    user=self.student, task=hw, defaults={'is_completed': True, 'attempts': 1}
                )

        set_lang_url = reverse('set_language')
        t11_stage1_url = reverse('courses:stage_detail', args=[11, 1])
        self.client.post(set_lang_url, {'lang': 'ru', 'next': t11_stage1_url})
        self.assertContains(self.client.get(t11_stage1_url), 'Приготовьтесь')
        self.client.post(set_lang_url, {'lang': 'uz', 'next': t11_stage1_url})
        self.assertContains(self.client.get(t11_stage1_url), 'Tayyor turing')
        self.client.post(set_lang_url, {'lang': 'kaa', 'next': t11_stage1_url})
        self.assertContains(self.client.get(t11_stage1_url), 'Tayar turıń')

    def test_yo_and_e_equivalence_across_task_types(self):
        from courses.validators import _normalize_yo, evaluate_task_submission

        self.assertEqual(_normalize_yo('Зелёный Ёжик'), 'Зеленый Ежик')

        output_task = StageTask(
            task_type='output_predict',
            prompt_ru='Test output',
            correct_answer={
                'by_lang': {
                    'ru': {'accepted': ['Округлённый: 86\nЗелёный ёж\nЁжик']},
                }
            },
        )
        self.assertTrue(
            evaluate_task_submission(
                output_task,
                {'answer': 'Округленный: 86\nЗеленый еж\nЕжик'},
                lang='ru',
            )['is_correct']
        )
        self.assertTrue(
            evaluate_task_submission(
                output_task,
                {'answer': '  Округленный: 86 \n Зеленый еж \n Ежик  '},
                lang='ru',
            )['is_correct']
        )
        output_ci_task = StageTask(
            task_type='output_predict',
            prompt_ru='Test output case-insensitive',
            correct_answer={
                'by_lang': {
                    'ru': {'accepted': ['Зелёный Ёжик'], 'case_sensitive': False},
                }
            },
        )
        self.assertTrue(
            evaluate_task_submission(
                output_ci_task,
                {'answer': '  зеленый ежик  '},
                lang='ru',
            )['is_correct']
        )

        blank_task = StageTask(
            task_type='fill_blank',
            prompt_ru='Test blank',
            correct_answer={
                'by_lang': {
                    'ru': {'blanks': [['зелёный'], ['Ёжик']]},
                }
            },
        )
        self.assertTrue(
            evaluate_task_submission(
                blank_task,
                {'blanks': ['зеленый', 'Ежик']},
                lang='ru',
            )['is_correct']
        )

        code_task = StageTask(
            task_type='code',
            prompt_ru='Test code',
            correct_answer={
                'by_lang': {
                    'ru': {
                        'expected_output': 'Округлённый: 86',
                        'required_patterns': ['Округлённый'],
                        'forbidden_patterns': ['счёт'],
                    },
                }
            },
        )
        self.assertTrue(
            evaluate_task_submission(
                code_task,
                {'code': 'print("Округленный: 86")', 'pyodide_passed': True},
                lang='ru',
            )['is_correct']
        )
        self.assertFalse(
            evaluate_task_submission(
                code_task,
                {'code': 'счет = 1\nprint("Округленный: 86")', 'pyodide_passed': True},
                lang='ru',
            )['is_correct']
        )

        worker_js = (Path(settings.BASE_DIR) / 'static' / 'js' / 'pyodide-worker.js').read_text(encoding='utf-8')
        self.assertIn('normalizeYo', worker_js)
        self.assertIn('__norm_yo__', worker_js)
        self.assertIn('testNs', worker_js)
        self.assertIn('normalizeYo(cfg.test_code)', worker_js)

    def test_simplified_tasks_and_screenshot_regressions(self):
        from courses.validators import _normalize_yo, evaluate_task_submission

        call_command('load_all_topics')

        # No unmentioned 25-dash separator lines anywhere in stage or homework tasks
        dash_line = '-' * 25
        for st_task in StageTask.objects.all():
            self.assertNotIn(dash_line, st_task.prompt_ru)
            self.assertNotIn(dash_line, st_task.prompt_uz)
            self.assertNotIn(dash_line, st_task.prompt_kaa)
        for hw_task in HomeworkTask.objects.all():
            self.assertNotIn(dash_line, hw_task.prompt_ru)
            self.assertNotIn(dash_line, hw_task.prompt_uz)
            self.assertNotIn(dash_line, hw_task.prompt_kaa)

        # Screenshot 1 regression check: Topic 3 Stage 5 Tasks 4-6
        t3 = Topic.objects.get(number=3)
        t3_s5 = t3.stages.get(number=5)
        t3_s5_t4 = t3_s5.tasks.get(number=4)
        self.assertIn('15.50\n8.7', t3_s5_t4.correct_answer['accepted'])
        t3_s5_t6 = t3_s5.tasks.get(number=6)
        self.assertIn('12.35', t3_s5_t6.hint_ru)
        self.assertNotIn('.45', t3_s5_t6.hint_ru)

        # Screenshot 2 regression check: Topic 3 Homework Task 4 accepts inline round() and 'е' instead of 'ё'
        hw4 = t3.homework_tasks.get(number=4)
        cfg_ru = hw4.correct_answer['by_lang']['ru']
        mock_inputs = list(cfg_ru['mock_inputs'])
        out_lines = []
        student_code = (
            'imya = input("Имя: ")\n'
            'ball_1 = float(input("Математика: "))\n'
            'ball_2 = float(input("Физика: "))\n'
            'ball_3 = float(input("Информатика: "))\n'
            'print(f"Ученик: {imya}")\n'
            'print(f"Средний балл: {round((ball_1+ball_2+ball_3)/3,2)}")\n'
            'print(f"Округленный: {round((ball_1+ball_2+ball_3)/3)}")\n'
        )
        def fake_input(prompt=''):
            ns['__input_calls__'] += 1
            return mock_inputs.pop(0)

        ns = {
            '__input_calls__': 0,
            'input': fake_input,
            'print': lambda *args: out_lines.append(' '.join(str(a) for a in args)),
        }
        exec(student_code, ns)
        stdout_str = '\n'.join(out_lines)
        self.assertEqual(_normalize_yo(stdout_str), _normalize_yo(cfg_ru['expected_output']))
        ns['__stdout__'] = stdout_str
        exec(cfg_ru['test_code'], ns)
        self.assertTrue(
            evaluate_task_submission(hw4, {'code': student_code, 'pyodide_passed': True}, lang='ru')['is_correct']
        )


class MonitoringDashboardTests(TestCase):
    """Tests for admin monitoring error tracking, topic difficulty, Top & Anti-Top analytics."""

    def setUp(self):
        self.topic1 = _create_full_topic(1, 'Переменные')
        self.topic2 = _create_full_topic(2, 'Условия')

        self.admin = User.objects.create_superuser(
            phone='+998900000099',
            first_name='Admin',
            last_name='Monitor',
            password='AdminPass123!',
        )
        self.top_student = User.objects.create_user(
            phone='+998901111111',
            first_name='Алишер',
            last_name='Каримов',
            password='Password123!',
            has_full_access=True,
            preferred_language='ru',
        )
        self.struggling_student = User.objects.create_user(
            phone='+998902222222',
            first_name='Дамир',
            last_name='Иванов',
            password='Password123!',
            has_full_access=True,
            preferred_language='ru',
        )

    def test_submission_tracks_wrong_attempts_and_preserves_after_success(self):
        client = Client()
        client.force_login(self.struggling_student)

        stage1 = self.topic1.stages.get(number=1)
        task1 = stage1.tasks.get(number=1)
        submit_url = reverse('courses:submit_stage_task', args=[task1.id])

        # Two wrong attempts
        bad1 = client.post(
            submit_url,
            data=json.dumps({'answer': 'wrong1'}),
            content_type='application/json',
        )
        bad2 = client.post(
            submit_url,
            data=json.dumps({'answer': 'wrong2'}),
            content_type='application/json',
        )
        self.assertFalse(bad1.json()['is_correct'])
        self.assertFalse(bad2.json()['is_correct'])

        prog = UserStageTaskProgress.objects.get(user=self.struggling_student, task=task1)
        self.assertEqual(prog.attempts, 2)
        self.assertEqual(prog.wrong_attempts, 2)
        self.assertTrue(bool(prog.last_error))
        self.assertIsNotNone(prog.last_error_at)
        self.assertFalse(prog.is_completed)

        # Solve all 10 tasks of stage 1 & stage 2 to unlock homework
        ok = client.post(
            submit_url,
            data=json.dumps({'answer': '1'}),
            content_type='application/json',
        )
        self.assertTrue(ok.json()['is_correct'])
        prog.refresh_from_db()
        self.assertTrue(prog.is_completed)
        self.assertEqual(prog.attempts, 3)
        self.assertEqual(prog.wrong_attempts, 2)

        for num in range(2, 11):
            t = stage1.tasks.get(number=num)
            UserStageTaskProgress.objects.create(
                user=self.struggling_student,
                task=t,
                is_completed=True,
                attempts=1,
            )
        stage2 = self.topic1.stages.get(number=2)
        for t in stage2.tasks.all():
            UserStageTaskProgress.objects.create(
                user=self.struggling_student,
                task=t,
                is_completed=True,
                attempts=1,
            )

        hw1 = self.topic1.homework_tasks.get(number=1)
        hw_url = reverse('courses:submit_homework_task', args=[hw1.id])
        bad_hw = client.post(
            hw_url,
            data=json.dumps({'answer': 'wrong_hw'}),
            content_type='application/json',
        )
        self.assertFalse(bad_hw.json()['is_correct'])
        hw_prog = UserHomeworkTaskProgress.objects.get(user=self.struggling_student, task=hw1)
        self.assertEqual(hw_prog.wrong_attempts, 1)
        self.assertTrue(bool(hw_prog.last_error))

    def test_monitoring_permissions_and_analytics_views(self):
        from courses.analytics import build_monitoring_dashboard_data, build_student_monitoring_data

        # Anonymous & non-staff cannot access monitoring
        anon_client = Client()
        self.assertEqual(anon_client.get(reverse('admin_monitoring')).status_code, 302)

        student_client = Client()
        student_client.force_login(self.top_student)
        self.assertEqual(student_client.get(reverse('admin_monitoring')).status_code, 302)
        self.assertEqual(
            student_client.get(reverse('admin_monitoring_student', args=[self.top_student.id])).status_code,
            302,
        )

        # Populate Topic 1 clean completion for top_student (easy topic / 0 errors)
        for t in StageTask.objects.filter(stage__topic=self.topic1):
            UserStageTaskProgress.objects.create(
                user=self.top_student,
                task=t,
                is_completed=True,
                attempts=1,
                wrong_attempts=0,
            )
        for hw in HomeworkTask.objects.filter(topic=self.topic1):
            UserHomeworkTaskProgress.objects.create(
                user=self.top_student,
                task=hw,
                is_completed=True,
                attempts=1,
                wrong_attempts=0,
            )

        # Struggling student has mistakes on Topic 2 Stage 1 Task #3 and HW #1
        t2_stage1 = self.topic2.stages.get(number=1)
        bad_task = t2_stage1.tasks.get(number=3)
        UserStageTaskProgress.objects.create(
            user=self.struggling_student,
            task=bad_task,
            is_completed=False,
            attempts=4,
            wrong_attempts=4,
            last_error='Неверный вывод программы',
            submitted_answer={'answer': '999'},
        )
        t2_hw = self.topic2.homework_tasks.get(number=1)
        UserHomeworkTaskProgress.objects.create(
            user=self.struggling_student,
            task=t2_hw,
            is_completed=True,
            attempts=3,
            wrong_attempts=2,
            last_error='Синтаксическая ошибка Python',
            submitted_answer={'answer': '1'},
        )

        data = build_monitoring_dashboard_data()
        self.assertEqual(data['summary']['total_students'], 2)
        self.assertEqual(data['summary']['total_wrong_attempts'], 6)
        self.assertEqual(data['top_students'][0]['user'].id, self.top_student.id)
        self.assertEqual(data['antitop_students'][0]['user'].id, self.struggling_student.id)
        self.assertEqual(data['summary']['hardest_topic']['topic'].number, 2)
        self.assertEqual(data['summary']['easiest_topic']['topic'].number, 1)
        self.assertEqual(data['problematic_tasks'][0]['total_wrong'], 4)

        student_detail = build_student_monitoring_data(self.struggling_student)
        self.assertEqual(student_detail['total_wrong'], 6)
        self.assertEqual(student_detail['stuck_count'], 1)
        self.assertEqual(len(student_detail['mistakes']), 2)

        # Staff user renders all monitoring pages cleanly
        admin_client = Client()
        admin_client.force_login(self.admin)

        dash_resp = admin_client.get(reverse('admin_monitoring'))
        self.assertEqual(dash_resp.status_code, 200)
        self.assertContains(dash_resp, 'Алишер Каримов')
        self.assertContains(dash_resp, 'Дамир Иванов')
        self.assertContains(dash_resp, 'Условия')

        filtered_resp = admin_client.get(reverse('admin_monitoring') + '?topic=2')
        self.assertEqual(filtered_resp.status_code, 200)
        self.assertContains(filtered_resp, 'Этап 1')

        detail_resp = admin_client.get(
            reverse('admin_monitoring_student', args=[self.struggling_student.id])
        )
        self.assertEqual(detail_resp.status_code, 200)
        self.assertContains(detail_resp, 'Неверный вывод программы')
        self.assertContains(detail_resp, '999')
