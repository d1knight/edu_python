"""Tests for custom phone-based User model, registration, login, and Jazzmin UserAdmin."""

import json

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import normalize_phone
from courses.models import Topic

User = get_user_model()


class AccountsTests(TestCase):
    """Verify phone auth, initial zero access, avatar initials, and admin actions."""

    def test_phone_normalization_and_initials(self):
        self.assertEqual(normalize_phone('+998 (90) 123-45-67'), '+998901234567')
        user = User.objects.create_user(
            phone='998 90 111 22 33',
            first_name='Azamat',
            last_name='Karimov',
            password='secret123',
        )
        self.assertEqual(user.phone, '+998901112233')
        self.assertEqual(user.get_initials(), 'AK')
        self.assertFalse(user.has_full_access)
        self.assertFalse(user.has_any_access())
        self.assertFalse(user.has_admin_access_to_topic(1))

    def test_register_and_login_flow(self):
        client = Client()
        resp = client.post(
            reverse('accounts:register'),
            {
                'phone': '+998 91 555-66-77',
                'first_name': 'Dilnoza',
                'last_name': 'Saparova',
                'password1': 'StrongPass123!',
                'password2': 'StrongPass123!',
            },
        )
        self.assertRedirects(resp, reverse('courses:dashboard'))
        user = User.objects.get(phone='+998915556677')
        self.assertFalse(user.has_any_access())

        client.logout()
        login_resp = client.post(
            reverse('accounts:login'),
            {
                'phone': '+998 (91) 555-66-77',
                'password': 'StrongPass123!',
            },
        )
        self.assertRedirects(login_resp, reverse('courses:dashboard'))

    def test_partial_range_validation(self):
        user = User(
            phone='+998901234000',
            first_name='Test',
            last_name='User',
            access_from_topic=5,
            access_to_topic=2,
        )
        with self.assertRaises(ValidationError):
            user.clean()

    def test_jazzmin_admin_checkboxes_toggle_and_actions(self):
        topic1 = Topic.objects.create(
            number=1,
            title_ru='Переменные',
            title_uz="O'zgaruvchilar",
            title_kaa='Ózgeriwshiler',
        )
        Topic.objects.create(
            number=2,
            title_ru='Числа',
            title_uz='Sonlar',
            title_kaa='Sanlar',
        )
        Topic.objects.create(
            number=3,
            title_ru='Строки',
            title_uz='Matnlar',
            title_kaa='Tekstler',
        )
        admin_user = User.objects.create_superuser(
            phone='+998900000099',
            first_name='Admin',
            last_name='Root',
            password='AdminPass123!',
        )
        student = User.objects.create_user(
            phone='+998900000088',
            first_name='Student',
            last_name='One',
            password='StudentPass123!',
        )
        client = Client()
        client.force_login(admin_user)

        changelist_url = reverse('admin:accounts_user_changelist')
        resp = client.get(changelist_url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Тема №1: Переменные')
        self.assertContains(resp, 'topic-access-open-btn')
        self.assertContains(resp, 'topic-access-catalog')

        toggle_url = reverse('admin:accounts_user_toggle_access', args=[student.pk])

        # Toggle topic 1 ON via checkbox endpoint
        res_on = client.post(
            toggle_url,
            data=json.dumps({'mode': 'topic', 'topic_id': topic1.id, 'enabled': True}),
            content_type='application/json',
        )
        self.assertEqual(res_on.status_code, 200)
        self.assertTrue(res_on.json()['ok'])
        self.assertEqual(res_on.json()['summary_text'], 'Тема №1 (1/3)')
        student.refresh_from_db()
        self.assertTrue(student.has_admin_access_to_topic(1))
        self.assertFalse(student.has_full_access)

        # Toggle topic 1 OFF via checkbox endpoint
        res_off = client.post(
            toggle_url,
            data=json.dumps({'mode': 'topic', 'topic_id': topic1.id, 'enabled': False}),
            content_type='application/json',
        )
        self.assertEqual(res_off.status_code, 200)
        self.assertEqual(res_off.json()['summary_text'], 'Нет доступа (0/3)')
        student.refresh_from_db()
        self.assertFalse(student.has_admin_access_to_topic(1))

        # Quick range 1..2
        res_range = client.post(
            toggle_url,
            data=json.dumps({'mode': 'range', 'upto': 2}),
            content_type='application/json',
        )
        self.assertEqual(res_range.status_code, 200)
        self.assertEqual(res_range.json()['summary_text'], 'Темы 1–2 (2/3)')
        student.refresh_from_db()
        self.assertTrue(student.has_admin_access_to_topic(1))
        self.assertTrue(student.has_admin_access_to_topic(2))
        self.assertFalse(student.has_admin_access_to_topic(3))

        # Clear all
        res_clear = client.post(
            toggle_url,
            data=json.dumps({'mode': 'clear'}),
            content_type='application/json',
        )
        self.assertEqual(res_clear.status_code, 200)
        self.assertEqual(res_clear.json()['summary_text'], 'Нет доступа (0/3)')

        # Toggle full access ON via checkbox endpoint
        res_full = client.post(
            toggle_url,
            data=json.dumps({'mode': 'full', 'topic_id': None, 'enabled': True}),
            content_type='application/json',
        )
        self.assertEqual(res_full.status_code, 200)
        self.assertEqual(res_full.json()['summary_text'], 'Полный доступ (3/3)')
        student.refresh_from_db()
        self.assertTrue(student.has_full_access)

        # Action: revoke access clears both has_full_access and allowed_topics
        student.has_full_access = False
        student.save()
        student.allowed_topics.add(topic1)
        client.post(
            changelist_url,
            {'action': 'revoke_access', '_selected_action': [student.pk]},
        )
        student.refresh_from_db()
        self.assertFalse(student.has_any_access())
        self.assertEqual(student.allowed_topics.count(), 0)

        # Action: grant full access
        client.post(
            changelist_url,
            {'action': 'grant_full_access', '_selected_action': [student.pk]},
        )
        student.refresh_from_db()
        self.assertTrue(student.has_full_access)

        # Non-staff user gets 403/redirect on toggle endpoint
        client.force_login(student)
        forbidden = client.post(
            toggle_url,
            data=json.dumps({'mode': 'full', 'topic_id': None, 'enabled': True}),
            content_type='application/json',
        )
        self.assertIn(forbidden.status_code, (302, 403))
