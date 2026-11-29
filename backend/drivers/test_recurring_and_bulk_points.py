"""Automated recurring point awards and bulk point adjustments."""

from datetime import date
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Notification, SponsorAccount, SponsorCompany
from accounts.tests.common import enroll_totp

from .models import PointTransaction, RecurringPointRule
from .services.recurring import run_recurring_rules
from .testing import create_driver


class PointFixtures(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.alpha = SponsorCompany.objects.create(name='Alpha Logistics')
        cls.beta = SponsorCompany.objects.create(name='Beta Transit')
        cls.sponsor = User.objects.create_user(username='alpha.sponsor')
        SponsorAccount.objects.create(user=cls.sponsor, company=cls.alpha)
        enroll_totp(cls.sponsor)
        cls.beta_sponsor = User.objects.create_user(username='beta.sponsor')
        SponsorAccount.objects.create(user=cls.beta_sponsor, company=cls.beta)
        enroll_totp(cls.beta_sponsor)

        def driver(username, sponsor, status_):
            return create_driver(
                user=User.objects.create_user(username=username),
                name=username.replace('.', ' ').title(),
                sponsor=sponsor,
                status=status_,
            )

        cls.alice = driver('alice.driver', cls.alpha, 'approved')
        cls.bob = driver('bob.driver', cls.alpha, 'approved')
        cls.pending = driver('pat.pending', cls.alpha, 'pending')
        cls.cora = driver('cora.driver', cls.beta, 'approved')

    def balance(self, driver, sponsor=None):
        return driver.point_balance_for((sponsor or self.alpha).pk)


class RecurringPointRuleTests(PointFixtures):
    def rule(self, **fields):
        defaults = {
            'sponsor': self.alpha,
            'points': 10,
            'reason': 'Monthly safe driving',
            'frequency': RecurringPointRule.MONTHLY,
        }
        return RecurringPointRule.objects.create(**{**defaults, **fields})

    def test_awards_every_approved_driver_and_marks_the_period(self):
        rule = self.rule()

        with self.captureOnCommitCallbacks(execute=True):
            [result] = run_recurring_rules(date(2026, 11, 29))

        self.assertEqual(result.awarded, 2)
        self.assertEqual(self.balance(self.alice), 10)
        self.assertEqual(self.balance(self.bob), 10)
        self.assertEqual(self.balance(self.pending), 0)
        self.assertEqual(self.balance(self.cora, self.beta), 0)
        entry = PointTransaction.objects.filter(driver=self.alice).get()
        self.assertIsNone(entry.changed_by_user)
        self.assertEqual(entry.reason, 'Monthly safe driving')
        rule.refresh_from_db()
        self.assertEqual(rule.last_run_period, '2026-11')
        # Drivers get the usual points notification.
        self.assertTrue(
            Notification.objects.filter(user=self.alice.user, message__contains='Monthly').exists()
        )

    def test_runs_once_per_period(self):
        self.rule()
        self.rule(frequency=RecurringPointRule.WEEKLY, points=5, reason='Weekly')
        self.rule(frequency=RecurringPointRule.DAILY, points=1, reason='Daily')

        run_recurring_rules(date(2026, 11, 23))  # Monday, ISO week 48
        run_recurring_rules(date(2026, 11, 24))  # same week and month, next day
        run_recurring_rules(date(2026, 11, 29))  # Sunday, still week 48

        # Monthly once, weekly once, daily three times.
        self.assertEqual(self.balance(self.alice), 10 + 5 + 3)

        run_recurring_rules(date(2026, 11, 30))  # Monday, week 49
        self.assertEqual(self.balance(self.alice), 10 + 5 * 2 + 4)

    def test_inactive_rules_do_not_run(self):
        self.rule(is_active=False)

        self.assertEqual(run_recurring_rules(date(2026, 11, 29)), [])
        self.assertEqual(self.balance(self.alice), 0)

    def test_sponsor_limits_apply_at_run_time(self):
        self.rule(points=10)
        self.alpha.max_points_per_transaction = 5
        self.alpha.save()

        [result] = run_recurring_rules(date(2026, 11, 29))

        self.assertEqual(result.awarded, 0)
        self.assertEqual(len(result.failures), 2)
        self.assertEqual(self.balance(self.alice), 0)

    def test_a_deduction_skips_drivers_without_enough_points(self):
        PointTransaction.objects.create(
            driver=self.alice,
            sponsor=self.alpha,
            changed_by_user=self.sponsor,
            point_change=20,
            reason='Start',
        )
        self.rule(points=-5, reason='Monthly fee')

        [result] = run_recurring_rules(date(2026, 11, 29))

        self.assertEqual(result.awarded, 1)
        self.assertEqual(self.balance(self.alice), 15)
        self.assertEqual(self.balance(self.bob), 0)
        self.assertEqual([name for name, _ in result.failures], ['Bob Driver'])

    def test_management_command(self):
        self.rule()
        out = StringIO()

        call_command('award_recurring_points', '--date', '2026-11-29', stdout=out)
        call_command('award_recurring_points', '--date', '2026-11-29', stdout=out)

        self.assertIn('2 driver(s) awarded', out.getvalue())
        self.assertIn('0 rule(s) ran', out.getvalue())
        self.assertEqual(self.balance(self.alice), 10)

    def test_history_shows_automated(self):
        self.rule()
        run_recurring_rules(date(2026, 11, 29))
        self.client.force_authenticate(self.sponsor)

        response = self.client.get(reverse('point-history'), {'driver': self.alice.pk})

        self.assertEqual(response.data[0]['changed_by_name'], 'Automated')

    def test_sponsor_manages_only_their_own_rules(self):
        self.client.force_authenticate(self.sponsor)
        created = self.client.post(
            reverse('point-rule-list'),
            {'points': 25, 'reason': '  Safe   month ', 'frequency': 'monthly'},
            format='json',
        )
        self.assertEqual(created.status_code, status.HTTP_201_CREATED, created.data)
        self.assertEqual(created.data['reason'], 'Safe month')
        rule = RecurringPointRule.objects.get(pk=created.data['id'])
        self.assertEqual((rule.sponsor, rule.created_by), (self.alpha, self.sponsor))

        paused = self.client.patch(
            reverse('point-rule-detail', args=[rule.pk]), {'is_active': False}, format='json'
        )
        self.assertEqual(paused.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(self.beta_sponsor)
        self.assertEqual(self.client.get(reverse('point-rule-list')).data, [])
        other = self.client.delete(reverse('point-rule-detail', args=[rule.pk]))
        self.assertEqual(other.status_code, status.HTTP_404_NOT_FOUND)

        self.client.force_authenticate(self.alice.user)
        self.assertEqual(
            self.client.get(reverse('point-rule-list')).status_code, status.HTTP_403_FORBIDDEN
        )

    def test_rule_validation(self):
        self.alpha.max_points_per_transaction = 50
        self.alpha.save()
        self.client.force_authenticate(self.sponsor)
        url = reverse('point-rule-list')

        for payload, field in (
            ({'points': 0, 'reason': 'x', 'frequency': 'daily'}, 'points'),
            ({'points': 51, 'reason': 'x', 'frequency': 'daily'}, 'points'),
            ({'points': 5, 'reason': '   ', 'frequency': 'daily'}, 'reason'),
            ({'points': 5, 'reason': 'x', 'frequency': 'hourly'}, 'frequency'),
        ):
            with self.subTest(payload=payload):
                response = self.client.post(url, payload, format='json')
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(field, response.data)


class BulkPointAdjustmentTests(PointFixtures):
    url = reverse('driver-bulk-points')

    def post(self, user=None, **payload):
        self.client.force_authenticate(user or self.sponsor)
        return self.client.post(self.url, payload, format='json')

    def test_adjusts_selected_drivers(self):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.post(
                driver_ids=[self.alice.pk, self.bob.pk], point_change=15, reason='Holiday bonus'
            )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data['adjusted'], 2)
        self.assertEqual(self.balance(self.alice), 15)
        self.assertEqual(self.balance(self.bob), 15)
        self.assertEqual(
            set(PointTransaction.objects.values_list('changed_by_user', 'reason')),
            {(self.sponsor.pk, 'Holiday bonus')},
        )

    def test_all_means_every_approved_driver(self):
        response = self.post(driver_ids='all', point_change=5, reason='Everyone')

        self.assertEqual(response.data['adjusted'], 2)
        self.assertEqual(self.balance(self.pending), 0)
        self.assertEqual(self.balance(self.cora, self.beta), 0)

    def test_reason_is_required(self):
        response = self.post(driver_ids=[self.alice.pk], point_change=5, reason='  ')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('reason', response.data)
        self.assertFalse(PointTransaction.objects.exists())

    def test_other_sponsors_and_pending_drivers_are_refused(self):
        for driver in (self.cora, self.pending):
            with self.subTest(driver=driver.name):
                response = self.post(
                    driver_ids=[self.alice.pk, driver.pk], point_change=5, reason='x'
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn('driver_ids', response.data)
        self.assertFalse(PointTransaction.objects.exists())

    def test_all_or_nothing(self):
        PointTransaction.objects.create(
            driver=self.alice,
            sponsor=self.alpha,
            changed_by_user=self.sponsor,
            point_change=20,
            reason='Start',
        )

        response = self.post(driver_ids='all', point_change=-10, reason='Late logs')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('Bob Driver', response.data['point_change'][0])
        self.assertEqual(self.balance(self.alice), 20)

    def test_bad_payloads(self):
        for ids in ([], 'some', [True], ['1']):
            with self.subTest(ids=ids):
                response = self.post(driver_ids=ids, point_change=5, reason='x')
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_drivers_cannot_bulk_adjust(self):
        response = self.post(self.alice.user, driver_ids='all', point_change=5, reason='x')

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
