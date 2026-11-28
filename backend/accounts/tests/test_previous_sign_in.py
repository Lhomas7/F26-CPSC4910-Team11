from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.test import APIClient, APITestCase

from drivers.testing import create_driver

from ..middleware import IMPERSONATION_ROLE_KEY, IMPERSONATION_STARTED_KEY, IMPERSONATION_TARGET_KEY
from .common import enroll_totp

PASSWORD = 'ExamplePassword123!'


class PreviousSignInTests(APITestCase):
    """The session remembers the sign-in before this one, for "since your last visit"."""

    login_url = reverse('accounts:login')
    me_url = reverse('accounts:me')

    @classmethod
    def setUpTestData(cls):
        cls.driver_user = get_user_model().objects.create_user(
            username='visit.driver', password=PASSWORD, email='visit@example.com'
        )
        create_driver(user=cls.driver_user, name='Visit Driver', status='approved')

    def setUp(self):
        cache.clear()

    def sign_in(self, client=None):
        client = client or self.client
        response = client.post(
            self.login_url, {'username': 'visit.driver', 'password': PASSWORD}, format='json'
        )
        self.assertEqual(response.status_code, 200, response.data)
        return response

    def test_a_first_sign_in_has_no_previous_visit(self):
        response = self.sign_in()
        self.assertIsNone(response.data['session']['previous_sign_in'])
        self.assertIsNone(self.client.get(self.me_url).data['user']['session']['previous_sign_in'])

    def test_a_later_sign_in_reports_the_one_before_it(self):
        earlier = timezone.now() - timedelta(days=3)
        get_user_model().objects.filter(pk=self.driver_user.pk).update(last_login=earlier)

        self.sign_in()
        reported = self.client.get(self.me_url).data['user']['session']['previous_sign_in']

        self.assertEqual(parse_datetime(reported), earlier)
        # Django still records this sign-in as the latest one.
        self.driver_user.refresh_from_db()
        self.assertGreater(self.driver_user.last_login, earlier)

    def test_the_previous_visit_stays_put_for_the_whole_session(self):
        earlier = timezone.now() - timedelta(days=1)
        get_user_model().objects.filter(pk=self.driver_user.pk).update(last_login=earlier)
        self.sign_in()
        first = self.client.get(self.me_url).data['user']['session']['previous_sign_in']
        second = self.client.get(self.me_url).data['user']['session']['previous_sign_in']
        self.assertEqual(first, second)

    def test_not_reported_while_an_administrator_views_as_the_driver(self):
        admin = get_user_model().objects.create_user(username='visit.admin', is_staff=True)
        enroll_totp(admin)
        client = APIClient()
        client.force_login(admin)
        session = client.session
        session['previous_sign_in'] = timezone.now().isoformat()
        session[IMPERSONATION_TARGET_KEY] = self.driver_user.pk
        session[IMPERSONATION_STARTED_KEY] = timezone.now().isoformat()
        session[IMPERSONATION_ROLE_KEY] = 'driver'
        session.save()

        me = client.get(self.me_url).data['user']
        self.assertEqual(me['account_type'], 'driver')
        self.assertIsNone(me['session']['previous_sign_in'])
