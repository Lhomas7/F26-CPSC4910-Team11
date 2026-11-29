import csv
from datetime import timedelta
from io import StringIO

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import SponsorAccount, SponsorCompany
from accounts.tests.common import enroll_totp
from drivers.models import PointTransaction
from drivers.testing import add_membership, create_driver


class PointTrackingReportTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alpha = SponsorCompany.objects.create(name='Alpha Logistics')
        cls.beta = SponsorCompany.objects.create(name='Beta Transit')
        cls.sponsor = User.objects.create_user(
            username='alpha.sponsor', first_name='Ann', last_name='Alpha'
        )
        SponsorAccount.objects.create(user=cls.sponsor, company=cls.alpha)
        enroll_totp(cls.sponsor)
        cls.beta_sponsor = User.objects.create_user(username='beta.sponsor')
        SponsorAccount.objects.create(user=cls.beta_sponsor, company=cls.beta)
        enroll_totp(cls.beta_sponsor)
        cls.alice = create_driver(
            user=User.objects.create_user(username='alice.driver'),
            name='Alice Driver',
            sponsor=cls.alpha,
            status='approved',
        )
        # Bob drives for both organizations; Beta's points must never show for Alpha.
        cls.bob = create_driver(
            user=User.objects.create_user(username='bob.driver'),
            name='Bob Driver',
            sponsor=cls.alpha,
            status='approved',
        )
        add_membership(cls.bob, cls.beta)
        cls.cora = create_driver(
            user=User.objects.create_user(username='cora.driver'),
            name='Cora Driver',
            sponsor=cls.beta,
            status='approved',
        )
        # A former driver, with history, still appears in Alpha's report.
        cls.dana = create_driver(
            user=User.objects.create_user(username='dana.driver'),
            name='Dana Driver',
            sponsor=cls.alpha,
            status='dropped',
        )
        cls.award = cls.entry(cls.alice, cls.alpha, cls.sponsor, 100, 'Safe week')
        cls.entry(cls.alice, cls.alpha, cls.alice.user, -30, 'Order #4')
        cls.entry(cls.alice, cls.alpha, None, 10, 'Monthly safe driving')
        cls.entry(cls.bob, cls.alpha, cls.sponsor, 5, 'On time')
        cls.entry(cls.bob, cls.beta, cls.beta_sponsor, 999, 'Beta bonus')
        cls.entry(cls.cora, cls.beta, cls.beta_sponsor, 40, 'Beta only')
        cls.entry(cls.dana, cls.alpha, cls.sponsor, 15, 'Before leaving')

    @staticmethod
    def entry(driver, sponsor, actor, points, reason):
        return PointTransaction.objects.create(
            driver=driver,
            sponsor=sponsor,
            changed_by_user=actor,
            point_change=points,
            reason=reason,
        )

    def get(self, user=None, name='reports:sponsor-points', **params):
        self.client.force_authenticate(user or self.sponsor)
        return self.client.get(reverse(name), params)

    def groups(self, response):
        return {group['driver']['name']: group for group in response.data['drivers']}

    def test_groups_by_driver_with_totals_and_change_details(self):
        response = self.get()

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        groups = self.groups(response)
        self.assertEqual(set(groups), {'Alice Driver', 'Bob Driver', 'Dana Driver'})
        alice = groups['Alice Driver']
        self.assertEqual(alice['total_points'], 80)
        self.assertEqual(
            [(c['points'], c['type'], c['changed_by'], c['reason']) for c in alice['changes']],
            [
                (10, 'automated', 'Automated', 'Monthly safe driving'),
                (-30, 'purchase', 'Alice Driver', 'Order #4'),
                (100, 'adjustment', 'Ann Alpha', 'Safe week'),
            ],
        )
        # Bob's Beta points stay with Beta.
        self.assertEqual(groups['Bob Driver']['total_points'], 5)
        self.assertEqual(response.data['summary']['points_added'], 130)
        self.assertEqual(response.data['summary']['points_removed'], 30)

    def test_one_driver(self):
        response = self.get(driver_id=self.bob.pk)

        self.assertEqual(list(self.groups(response)), ['Bob Driver'])

    def test_driver_from_another_sponsor_is_rejected(self):
        response = self.get(driver_id=self.cora.pk)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('driver_id', response.data)

    def test_date_range_filters_changes_but_not_the_total(self):
        PointTransaction.objects.filter(pk=self.award.pk).update(
            changed_at=timezone.now() - timedelta(days=40)
        )
        today = timezone.now().date().isoformat()

        alice = self.groups(self.get(start_date=today))['Alice Driver']

        self.assertEqual(alice['total_points'], 80)
        self.assertEqual(alice['period_change'], -20)
        self.assertNotIn('Safe week', [change['reason'] for change in alice['changes']])

    def test_former_driver_without_changes_in_range_is_left_out(self):
        future = (timezone.now() + timedelta(days=1)).date().isoformat()

        groups = self.groups(self.get(start_date=future))

        # Approved drivers always appear; a former driver only with activity.
        self.assertEqual(set(groups), {'Alice Driver', 'Bob Driver'})

    def test_undone_adjustments_are_left_out(self):
        PointTransaction.objects.filter(pk=self.award.pk).update(undone_at=timezone.now())

        alice = self.groups(self.get())['Alice Driver']

        self.assertEqual(alice['total_points'], -20)
        self.assertNotIn('Safe week', [change['reason'] for change in alice['changes']])

    def test_options_list_current_and_former_drivers_of_this_sponsor(self):
        response = self.get(name='reports:sponsor-points-options')

        self.assertEqual(
            [(d['name'], d['status']) for d in response.data['drivers']],
            [('Alice Driver', 'approved'), ('Bob Driver', 'approved'), ('Dana Driver', 'dropped')],
        )

    def test_csv_export(self):
        response = self.get(name='reports:sponsor-points-export', file_format='csv')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('driver-point-tracking-', response['Content-Disposition'])
        rows = list(csv.reader(StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(
            rows[0][:8],
            [
                'Driver',
                'Username',
                'Total points',
                'Date (UTC)',
                'Point change',
                'Type',
                'Changed by',
                'Reason',
            ],
        )
        alice_rows = [row for row in rows[1:] if row[0] == 'Alice Driver']
        self.assertEqual(len(alice_rows), 3)
        self.assertEqual(
            alice_rows[2][2:3] + alice_rows[2][4:8],
            ['80', '100', 'Adjustment', 'Ann Alpha', 'Safe week'],
        )
        self.assertEqual(rows[1][8:11], ['Driver Point Tracking', 'Alpha Logistics', 'All drivers'])
        self.assertNotIn('Beta bonus', response.content.decode('utf-8-sig'))

    def test_drivers_and_admins_are_denied(self):
        admin = User.objects.create_superuser(username='points.admin', password='x')
        enroll_totp(admin)

        self.assertEqual(self.get(self.alice.user).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.get(admin).status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_viewing_as_the_sponsor_can_run_it(self):
        admin = User.objects.create_user(username='points.admin', is_staff=True)
        enroll_totp(admin)
        self.client.force_login(admin)
        started = self.client.post(
            reverse('accounts:admin-impersonation-start', args=[self.sponsor.pk])
        )
        self.assertEqual(started.status_code, status.HTTP_200_OK, started.content)

        response = self.client.get(reverse('reports:sponsor-points'))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['scope']['sponsor_name'], 'Alpha Logistics')
