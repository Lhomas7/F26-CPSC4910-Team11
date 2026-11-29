from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import PasswordChangeEvent, PasswordHistory, SponsorCompany
from accounts.password_validation import PASSWORD_HISTORY_DEPTH
from accounts.services.password_audit import mark_password_change
from drivers.testing import create_driver

from .common import enroll_totp

PASSWORD = 'ExamplePassword123!'
NEW_PASSWORD = 'BrandNewSecure44!'


def events(user):
    return list(PasswordChangeEvent.objects.filter(user=user).values_list('change_type', flat=True))


class PasswordChangePathTests(APITestCase):
    """Each password path writes exactly one audit event with the right type."""

    def setUp(self):
        cache.clear()
        User = get_user_model()
        self.admin = User.objects.create_superuser(username='audit.admin', password=PASSWORD)
        enroll_totp(self.admin)
        self.user = User.objects.create_user(
            username='audit.driver', email='audit.driver@example.com', password=PASSWORD
        )
        create_driver(user=self.user, name='Audit Driver', status='approved')
        PasswordChangeEvent.objects.all().delete()

    def test_self_change(self):
        self.client.force_authenticate(self.user)
        response = self.client.post(
            reverse('accounts:change-password'),
            {
                'current_password': PASSWORD,
                'password': NEW_PASSWORD,
                'password_confirm': NEW_PASSWORD,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        event = PasswordChangeEvent.objects.get(user=self.user)
        self.assertEqual(event.change_type, PasswordChangeEvent.SELF_CHANGE)
        self.assertEqual(event.changed_by, self.user)
        self.assertEqual(event.username, 'audit.driver')

    def test_email_reset(self):
        response = self.client.post(
            reverse('accounts:password-reset-confirm'),
            {
                'uid': urlsafe_base64_encode(force_bytes(self.user.pk)),
                'token': default_token_generator.make_token(self.user),
                'password': NEW_PASSWORD,
                'password_confirm': NEW_PASSWORD,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(events(self.user), [PasswordChangeEvent.EMAIL_RESET])

    def test_admin_set(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            reverse('accounts:admin-set-password', kwargs={'user_id': self.user.pk}),
            {
                'current_password': PASSWORD,
                'password': NEW_PASSWORD,
                'password_confirm': NEW_PASSWORD,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        event = PasswordChangeEvent.objects.get(user=self.user)
        self.assertEqual(event.change_type, PasswordChangeEvent.ADMIN_SET)
        self.assertEqual(event.changed_by, self.admin)

    def test_admin_create(self):
        company = SponsorCompany.objects.create(name='Audit Freight')
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            reverse('accounts:admin-user-list'),
            {
                'first_name': 'Jamie',
                'last_name': 'Rivera',
                'username': 'jamie.rivera',
                'email': 'jamie@example.com',
                'role': 'driver',
                'sponsor_org_id': company.id,
                'password': PASSWORD,
                'password_confirm': PASSWORD,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        event = PasswordChangeEvent.objects.get(username='jamie.rivera')
        self.assertEqual(event.change_type, PasswordChangeEvent.ACCOUNT_CREATED)
        self.assertEqual(event.changed_by, self.admin)

    def test_driver_registration(self):
        response = self.client.post(
            reverse('accounts:driver-register'),
            {
                'first_name': 'Reg',
                'last_name': 'Driver',
                'email': 'reg@example.com',
                'username': 'reg.driver',
                'password': PASSWORD,
                'password_confirm': PASSWORD,
                'accepted_terms': True,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        user = get_user_model().objects.get(username='reg.driver')
        self.assertEqual(events(user), [PasswordChangeEvent.ACCOUNT_CREATED])

    def test_failed_change_writes_nothing(self):
        self.client.force_authenticate(self.user)
        self.client.post(
            reverse('accounts:change-password'),
            {
                'current_password': 'wrong',
                'password': NEW_PASSWORD,
                'password_confirm': NEW_PASSWORD,
            },
            format='json',
        )

        self.assertEqual(events(self.user), [])


class PasswordChangeSignalTests(TestCase):
    def test_unlabelled_change_is_recorded_as_other(self):
        user = get_user_model().objects.create_user(username='plain', password=PASSWORD)
        self.assertEqual(events(user), [PasswordChangeEvent.ACCOUNT_CREATED])

        user.set_password(NEW_PASSWORD)
        user.save()

        self.assertEqual(
            events(user), [PasswordChangeEvent.OTHER, PasswordChangeEvent.ACCOUNT_CREATED]
        )

    def test_saving_without_a_new_password_writes_nothing(self):
        user = get_user_model().objects.create_user(username='plain', password=PASSWORD)
        user.first_name = 'Changed'
        user.save()

        self.assertEqual(len(events(user)), 1)

    def test_label_applies_once(self):
        user = get_user_model().objects.create_user(username='plain', password=PASSWORD)
        user.set_password(NEW_PASSWORD)
        mark_password_change(user, PasswordChangeEvent.SELF_CHANGE, changed_by=user)
        user.save()
        user.set_password('AnotherSecure55!')
        user.save()

        self.assertEqual(
            events(user)[:2], [PasswordChangeEvent.OTHER, PasswordChangeEvent.SELF_CHANGE]
        )

    def test_audit_is_never_pruned(self):
        user = get_user_model().objects.create_user(username='plain', password=PASSWORD)
        for number in range(PASSWORD_HISTORY_DEPTH + 3):
            user.set_password(f'RotatingSecure{number}!x')
            user.save()

        self.assertEqual(PasswordHistory.objects.filter(user=user).count(), PASSWORD_HISTORY_DEPTH)
        self.assertEqual(len(events(user)), PASSWORD_HISTORY_DEPTH + 4)

    def test_event_survives_user_deletion(self):
        user = get_user_model().objects.create_user(username='gone', password=PASSWORD)
        user.delete()

        event = PasswordChangeEvent.objects.get(username='gone')
        self.assertIsNone(event.user)
