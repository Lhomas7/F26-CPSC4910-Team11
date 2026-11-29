import csv
from datetime import timedelta
from io import StringIO

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import LoginAttempt, PasswordChangeEvent, SponsorAccount, SponsorCompany
from accounts.tests.common import enroll_totp
from drivers.models import DriverStatusChange, PointTransaction
from drivers.testing import create_driver


class AuditReportTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username='audit.admin', password='x')
        enroll_totp(cls.admin)
        cls.alpha = SponsorCompany.objects.create(name='Alpha Logistics')
        cls.beta = SponsorCompany.objects.create(name='Beta Transit')
        cls.alpha_sponsor = User.objects.create_user(
            username='alpha.sponsor', first_name='Ann', last_name='Alpha'
        )
        SponsorAccount.objects.create(user=cls.alpha_sponsor, company=cls.alpha)
        enroll_totp(cls.alpha_sponsor)
        cls.beta_sponsor = User.objects.create_user(username='beta.sponsor')
        SponsorAccount.objects.create(user=cls.beta_sponsor, company=cls.beta)
        enroll_totp(cls.beta_sponsor)
        cls.alice = create_driver(
            user=User.objects.create_user(username='alice.driver'),
            name='Alice Driver',
            sponsor=cls.alpha,
            status='approved',
        )
        cls.cora = create_driver(
            user=User.objects.create_user(username='cora.driver'),
            name='Cora Driver',
            sponsor=cls.beta,
            status='approved',
        )
        # A rejected applicant stays in the sponsor's audit history.
        cls.rex = create_driver(
            user=User.objects.create_user(username='rex.driver'),
            name='Rex Driver',
            sponsor=cls.alpha,
            status='rejected',
        )
        for driver, sponsor in ((cls.alice, cls.alpha), (cls.cora, cls.beta)):
            DriverStatusChange.objects.create(
                driver=driver, sponsor=sponsor, changed_by_user=None, action='applied'
            )
        DriverStatusChange.objects.create(
            driver=cls.rex,
            sponsor=cls.alpha,
            changed_by_user=cls.alpha_sponsor,
            action='rejected',
            reason='No CDL on file',
        )
        PointTransaction.objects.create(
            driver=cls.alice,
            sponsor=cls.alpha,
            changed_by_user=cls.alpha_sponsor,
            point_change=50,
            reason='Safe week',
        )
        PointTransaction.objects.create(
            driver=cls.cora,
            sponsor=cls.beta,
            changed_by_user=cls.beta_sponsor,
            point_change=-10,
            reason='Late delivery',
        )
        for user, ok in (
            (cls.alice.user, True),
            (cls.rex.user, False),
            (cls.cora.user, False),
            (cls.alpha_sponsor, True),
        ):
            LoginAttempt.objects.create(user=user, username=user.username, successful=ok)
        LoginAttempt.objects.create(user=None, username='ghost', successful=False)
        for user in (cls.alice.user, cls.cora.user):
            PasswordChangeEvent.objects.create(
                user=user, username=user.username, changed_by=user, change_type='self_change'
            )

    def get(self, user, name='reports:sponsor-audit', **params):
        self.client.force_authenticate(user)
        return self.client.get(reverse(name), params)

    def users(self, response, category=None):
        return {
            row['user']
            for row in response.data['results']
            if category is None or row['category'] == category
        }

    def test_sponsor_sees_only_own_drivers_in_every_category(self):
        response = self.get(self.alpha_sponsor)

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(self.users(response, 'applications'), {'Alice Driver', 'Rex Driver'})
        self.assertEqual(self.users(response, 'points'), {'Alice Driver'})
        self.assertEqual(self.users(response, 'logins'), {'alice.driver', 'rex.driver'})
        self.assertEqual(self.users(response, 'passwords'), {'alice.driver'})
        self.assertNotIn('view_as', {row['category'] for row in response.data['results']})
        self.assertEqual(response.data['scope']['sponsor_id'], self.alpha.pk)

    def test_sponsor_cannot_point_the_report_at_another_sponsor(self):
        response = self.get(self.alpha_sponsor, sponsor_id=self.beta.pk)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_sponsor_report_hides_unknown_usernames_and_sponsor_users(self):
        response = self.get(self.alpha_sponsor, category='logins')

        self.assertNotIn('ghost', self.users(response))
        self.assertNotIn('alpha.sponsor', self.users(response))

    def test_rows_carry_the_required_fields(self):
        response = self.get(self.alpha_sponsor, category='applications')

        rejection = next(row for row in response.data['results'] if row['user'] == 'Rex Driver')
        self.assertEqual(rejection['sponsor'], 'Alpha Logistics')
        self.assertEqual(rejection['action'], 'Rejected application')
        self.assertEqual(rejection['reason'], 'No CDL on file')
        self.assertEqual(rejection['actor'], 'Ann Alpha')

        points = self.get(self.alpha_sponsor, category='points').data['results']
        self.assertEqual(points[0]['points'], 50)
        self.assertEqual(points[0]['reason'], 'Safe week')

        logins = self.get(self.alpha_sponsor, category='logins').data['results']
        self.assertEqual(
            {row['user']: row['success'] for row in logins},
            {'alice.driver': True, 'rex.driver': False},
        )

    def test_undone_point_changes_are_included_and_labelled(self):
        entry = PointTransaction.objects.get(reason='Safe week')
        entry.undone_at = timezone.now()
        entry.undone_by_user = self.alpha_sponsor
        entry.save()

        rows = self.get(self.alpha_sponsor, category='points').data['results']

        self.assertEqual(len(rows), 1)
        self.assertIn('undone', rows[0]['action'])

    def test_date_range_filters_rows(self):
        old = timezone.now() - timedelta(days=30)
        LoginAttempt.objects.filter(username='alice.driver').update(timestamp=old)
        today = timezone.now().date().isoformat()

        response = self.get(self.alpha_sponsor, category='logins', start_date=today)

        self.assertEqual(self.users(response), {'rex.driver'})

    def test_invalid_filters_are_rejected(self):
        self.assertEqual(self.get(self.alpha_sponsor, category='nope').status_code, 400)
        self.assertEqual(self.get(self.alpha_sponsor, category='view_as').status_code, 400)
        self.assertEqual(
            self.get(
                self.alpha_sponsor, start_date='2026-02-01', end_date='2026-01-01'
            ).status_code,
            400,
        )

    def test_admin_all_sponsors_includes_everyone_and_unknown_usernames(self):
        response = self.get(self.admin, name='reports:audit', category='logins')

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(
            self.users(response),
            {'alice.driver', 'rex.driver', 'cora.driver', 'alpha.sponsor', 'ghost'},
        )

    def test_admin_single_sponsor_includes_its_sponsor_users(self):
        response = self.get(
            self.admin, name='reports:audit', category='logins', sponsor_id=self.beta.pk
        )

        self.assertEqual(self.users(response), {'cora.driver'})
        response = self.get(
            self.admin, name='reports:audit', category='logins', sponsor_id=self.alpha.pk
        )
        self.assertEqual(self.users(response), {'alice.driver', 'rex.driver', 'alpha.sponsor'})

    def test_password_rows_show_the_change_type(self):
        PasswordChangeEvent.objects.create(
            user=self.alice.user,
            username='alice.driver',
            changed_by=self.admin,
            change_type=PasswordChangeEvent.ADMIN_SET,
        )

        rows = self.get(self.admin, name='reports:audit', category='passwords').data['results']

        self.assertIn('Set by an administrator', {row['action'] for row in rows})

    def test_drivers_and_unenrolled_users_are_denied(self):
        self.assertEqual(self.get(self.alice.user).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.get(self.alice.user, name='reports:audit').status_code, status.HTTP_403_FORBIDDEN
        )
        # Admins use the admin report; the sponsor one is for sponsor accounts.
        self.assertEqual(self.get(self.admin).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.get(self.alpha_sponsor, name='reports:audit').status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_sponsor_csv_export(self):
        response = self.get(
            self.alpha_sponsor,
            name='reports:sponsor-audit-export',
            category='applications',
            file_format='csv',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertIn('audit-log-applications-', response['Content-Disposition'])
        rows = list(csv.reader(StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(
            rows[0][:9],
            [
                'Date (UTC)',
                'Category',
                'Sponsor',
                'User',
                'Performed by',
                'Action',
                'Points',
                'Reason',
                'Result',
            ],
        )
        self.assertEqual(len(rows), 3)
        self.assertEqual({row[3] for row in rows[1:]}, {'Alice Driver', 'Rex Driver'})
        self.assertEqual(rows[1][9:12], ['Audit Log', 'Alpha Logistics', 'Driver applications'])

    def test_admin_csv_export_requires_csv_format(self):
        response = self.get(self.admin, name='reports:audit-export', file_format='pdf')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

        response = self.get(self.admin, name='reports:audit-export', file_format='csv')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        body = response.content.decode('utf-8-sig')
        self.assertIn('ghost', body)
        self.assertIn('All sponsors', body)
