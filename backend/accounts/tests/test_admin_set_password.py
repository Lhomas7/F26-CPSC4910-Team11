from django.contrib.auth import get_user_model
from django.core import mail
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from drivers.testing import create_driver

from ..models import (
    AdminPasswordResetEvent,
    Notification,
    SponsorAccount,
    SponsorCompany,
    TrustedDevice,
)
from .common import enroll_totp

PASSWORD = 'ExamplePassword123!'
NEW_PASSWORD = 'BrandNewSecure44!'


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class AdminSetPasswordTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.admin = User.objects.create_user(
            username='set.admin', email='admin@example.com', password=PASSWORD, is_staff=True
        )
        enroll_totp(cls.admin)
        cls.other_admin = User.objects.create_user(
            username='set.other.admin', email='other@example.com', password=PASSWORD,
            is_staff=True,
        )
        cls.driver = User.objects.create_user(
            username='set.driver', email='driver@example.com', password=PASSWORD
        )
        create_driver(user=cls.driver, name='Set Driver')
        cls.sponsor = User.objects.create_user(
            username='set.sponsor', email='sponsor@example.com', password=PASSWORD
        )
        SponsorAccount.objects.create(
            user=cls.sponsor, company=SponsorCompany.objects.create(name='Set Freight')
        )

    def url(self, user):
        return reverse('accounts:admin-set-password', kwargs={'user_id': user.pk})

    def set_password(self, user, as_user=None, **overrides):
        self.client.force_authenticate(as_user or self.admin)
        payload = {
            'current_password': PASSWORD,
            'password': NEW_PASSWORD,
            'password_confirm': NEW_PASSWORD,
            **overrides,
        }
        return self.client.post(self.url(user), payload, format='json')

    def test_admin_sets_a_new_password_for_each_role(self):
        for target in (self.driver, self.sponsor, self.other_admin):
            with self.subTest(target=target.username):
                response = self.set_password(target)

                self.assertEqual(response.status_code, status.HTTP_200_OK)
                target.refresh_from_db()
                self.assertTrue(target.check_password(NEW_PASSWORD))
                event = AdminPasswordResetEvent.objects.get(target=target)
                self.assertEqual(event.action, 'admin_set')
                self.assertEqual(event.requested_by, self.admin)

    def test_target_is_signed_out_notified_and_forgets_trusted_browsers(self):
        target_client = APIClient()
        target_client.force_login(self.driver)
        TrustedDevice.objects.create(user=self.driver, token_hash='a' * 64)

        self.set_password(self.driver)

        me = target_client.get(reverse('accounts:me'))
        self.assertFalse(me.data['authenticated'])
        self.assertFalse(TrustedDevice.objects.filter(user=self.driver).exists())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['driver@example.com'])
        self.assertTrue(
            Notification.objects.filter(user=self.driver, category=Notification.SECURITY).exists()
        )

    def test_requires_the_admins_own_current_password(self):
        response = self.set_password(self.driver, current_password='WrongPassword123!')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('current_password', response.data)
        self.driver.refresh_from_db()
        self.assertTrue(self.driver.check_password(PASSWORD))
        self.assertFalse(AdminPasswordResetEvent.objects.exists())

    def test_new_password_follows_the_password_rules(self):
        for overrides in (
            {'password': 'short', 'password_confirm': 'short'},
            {'password_confirm': 'Different123!!'},
            {'password': PASSWORD, 'password_confirm': PASSWORD},
        ):
            with self.subTest(overrides=overrides):
                response = self.set_password(self.driver, **overrides)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.driver.refresh_from_db()
        self.assertTrue(self.driver.check_password(PASSWORD))

    def test_admin_cannot_use_it_on_their_own_account(self):
        self.assertEqual(self.set_password(self.admin).status_code, status.HTTP_404_NOT_FOUND)

    def test_only_mfa_enrolled_admins_can_set_passwords(self):
        for user in (self.sponsor, self.other_admin):
            with self.subTest(user=user.username):
                response = self.set_password(self.driver, as_user=user)
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.driver.refresh_from_db()
        self.assertTrue(self.driver.check_password(PASSWORD))


class AdminChangesOwnPasswordTests(APITestCase):
    """Administrators use the same self-service change as every other account."""

    def test_admin_changes_their_own_password(self):
        admin = get_user_model().objects.create_user(
            username='own.admin', password=PASSWORD, is_staff=True
        )
        self.client.force_authenticate(admin)

        response = self.client.post(
            reverse('accounts:change-password'),
            {
                'current_password': PASSWORD,
                'password': NEW_PASSWORD,
                'password_confirm': NEW_PASSWORD,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        admin.refresh_from_db()
        self.assertTrue(admin.check_password(NEW_PASSWORD))


class NoAdminEmailResetTests(APITestCase):
    """Administrator passwords never change through an emailed link."""

    def test_the_admin_reset_link_endpoints_are_gone(self):
        admin = get_user_model().objects.create_user(
            username='link.admin', email='link@example.com', password=PASSWORD, is_staff=True
        )
        enroll_totp(admin)
        other = get_user_model().objects.create_user(
            username='link.other', email='other.link@example.com', password=PASSWORD,
            is_staff=True,
        )
        self.client.force_authenticate(admin)

        request = self.client.post(
            f'/api/admin/admins/{other.pk}/password-reset/',
            {'current_password': PASSWORD},
            format='json',
        )
        confirm = self.client.post('/api/admin-password-reset/confirm/', {}, format='json')

        self.assertEqual(request.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(confirm.status_code, status.HTTP_404_NOT_FOUND)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_forgot_password_sends_nothing_for_an_admin(self):
        get_user_model().objects.create_user(
            username='forgot.admin', email='forgot.admin@example.com', password=PASSWORD,
            is_staff=True,
        )

        response = self.client.post(
            reverse('accounts:password-reset'), {'email': 'forgot.admin@example.com'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(mail.outbox, [])
