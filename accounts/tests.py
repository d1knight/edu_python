"""Tests for custom phone-based User model, registration, login, and Jazzmin UserAdmin."""

import json

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse

from accounts.models import AccessRequest, normalize_phone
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

    def test_access_request_submission_approve_and_reject_flow(self):
        t1 = Topic.objects.create(number=1, title_ru='Тема 1', title_uz='1-mavzu', title_kaa='1-tema')
        Topic.objects.create(number=2, title_ru='Тема 2', title_uz='2-mavzu', title_kaa='2-tema')
        t3 = Topic.objects.create(number=3, title_ru='Тема 3', title_uz='3-mavzu', title_kaa='3-tema')

        admin_user = User.objects.create_superuser(
            phone='+998900000101',
            first_name='Admin',
            last_name='Boss',
            password='AdminPass123!',
        )
        student = User.objects.create_user(
            phone='+998900000102',
            first_name='Kamol',
            last_name='Umarov',
            password='StudentPass123!',
        )

        # Student sees request button on dashboard and locked page
        client = Client()
        client.force_login(student)
        dash = client.get(reverse('courses:dashboard'))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, reverse('accounts:request_access'))

        # Student submits access request
        post_resp = client.post(
            reverse('accounts:request_access'),
            {'message': 'Группа Python-1, откройте пожалуйста'},
            follow=True,
        )
        self.assertEqual(post_resp.status_code, 200)
        self.assertEqual(AccessRequest.objects.filter(user=student, status=AccessRequest.STATUS_PENDING).count(), 1)
        self.assertContains(post_resp, 'Заявка на доступ отправлена')

        # Duplicate submit while pending does not create a second pending request
        client.post(reverse('accounts:request_access'), {'message': 'Повторный запрос'})
        self.assertEqual(AccessRequest.objects.filter(user=student).count(), 1)

        req1 = AccessRequest.objects.get(user=student)

        # Admin sees global notification script on /admin/ index and pending-summary JSON
        admin_client = Client()
        admin_client.force_login(admin_user)
        admin_idx_resp = admin_client.get(reverse('admin:index'))
        self.assertEqual(admin_idx_resp.status_code, 200)
        self.assertContains(admin_idx_resp, 'admin/js/admin_notifications.js')

        summary_url = reverse('admin:accounts_accessrequest_pending_summary')
        summary_resp = admin_client.get(summary_url)
        self.assertEqual(summary_resp.status_code, 200)
        summary_data = summary_resp.json()
        self.assertEqual(summary_data['count'], 1)
        self.assertEqual(summary_data['requests'][0]['name'], 'Kamol Umarov')

        # Non-staff student cannot query admin pending-summary endpoint
        self.assertIn(client.get(summary_url).status_code, (302, 403))

        ar_list_resp = admin_client.get(reverse('admin:accounts_accessrequest_changelist'))
        self.assertEqual(ar_list_resp.status_code, 200)
        self.assertContains(ar_list_resp, 'Kamol Umarov')
        self.assertContains(ar_list_resp, 'topic-access-open-btn')
        self.assertContains(ar_list_resp, 'topic-access-badge')
        self.assertContains(ar_list_resp, 'ar-btn-reject')
        self.assertContains(ar_list_resp, 'topic-access-catalog')

        # Non-staff student cannot call decide endpoint
        decide_url1 = reverse('admin:accounts_accessrequest_decide', args=[req1.pk])
        forbidden = client.post(
            decide_url1,
            data=json.dumps({'decision': 'approve_full'}),
            content_type='application/json',
        )
        self.assertIn(forbidden.status_code, (302, 403))

        # Admin rejects request with comment
        rej_resp = admin_client.post(
            decide_url1,
            data=json.dumps({'decision': 'reject', 'admin_comment': 'Укажите номер группы'}),
            content_type='application/json',
        )
        self.assertEqual(rej_resp.status_code, 200)
        self.assertEqual(rej_resp.json()['status'], AccessRequest.STATUS_REJECTED)
        req1.refresh_from_db()
        self.assertEqual(req1.status, AccessRequest.STATUS_REJECTED)
        self.assertEqual(req1.reviewed_by, admin_user)

        # Student sees rejection reason and can submit again
        dash_rej = client.get(reverse('courses:dashboard'))
        self.assertContains(dash_rej, 'Заявка на доступ отклонена')
        self.assertContains(dash_rej, 'Укажите номер группы')

        client.post(reverse('accounts:request_access'), {'message': 'Группа PB-12'})
        req2 = AccessRequest.objects.filter(user=student, status=AccessRequest.STATUS_PENDING).first()
        self.assertIsNotNone(req2)

        # Admin approves selectively (Topics 1 and 3 only, leaving Topic 2 locked)
        decide_url2 = reverse('admin:accounts_accessrequest_decide', args=[req2.pk])
        app_sel = admin_client.post(
            decide_url2,
            data=json.dumps({'decision': 'approve_selected', 'topic_ids': [t1.id, t3.id]}),
            content_type='application/json',
        )
        self.assertEqual(app_sel.status_code, 200)
        self.assertEqual(app_sel.json()['status'], AccessRequest.STATUS_APPROVED)
        student.refresh_from_db()
        self.assertTrue(student.has_admin_access_to_topic(1))
        self.assertFalse(student.has_admin_access_to_topic(2))
        self.assertTrue(student.has_admin_access_to_topic(3))
        self.assertEqual(admin_client.get(summary_url).json()['count'], 0)

        # Granting access via UserAdmin auto-resolves pending AccessRequests too
        client.post(
            reverse('accounts:request_access'),
            {'message': 'Откройте остальные темы', 'next': '/topics/2/'},
        )
        self.assertEqual(admin_client.get(summary_url).json()['count'], 1)
        toggle_resp = admin_client.post(
            reverse('admin:accounts_user_toggle_access', args=[student.pk]),
            data=json.dumps({'mode': 'full', 'topic_id': None, 'enabled': True}),
            content_type='application/json',
        )
        self.assertTrue(toggle_resp.json()['request_approved'])
        student.refresh_from_db()
        self.assertTrue(student.has_full_access)
        self.assertEqual(admin_client.get(summary_url).json()['count'], 0)
