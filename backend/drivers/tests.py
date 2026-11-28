from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import (
    AdminImpersonationEvent,
    DriverNotificationPreferences,
    Notification,
    SponsorAccount,
    SponsorCompany,
    SponsorDriverAlert,
    SponsorNotificationPreferences,
)
from accounts.tests.common import enroll_totp

from .models import (
    Driver,
    DriverNote,
    DriverSponsorMembership,
    DriverStatusChange,
    PointTransaction,
    SponsorBehavior,
)
from .services import MAX_POINT_ADJUSTMENT, PointAdjustmentError, adjust_driver_points
from .testing import add_membership, create_driver, membership_status


class PointTransactionModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = SponsorCompany.objects.create(name='Palmetto Freight')
        cls.sponsor_user = get_user_model().objects.create_user(
            username='points.sponsor',
            password='ExamplePassword123!',
        )
        SponsorAccount.objects.create(user=cls.sponsor_user, company=cls.company)
        cls.driver_user = get_user_model().objects.create_user(
            username='points.driver',
            password='ExamplePassword123!',
        )
        cls.driver = create_driver(
            user=cls.driver_user,
            name='Points Driver',
            sponsor=cls.company,
            status='approved',
        )

    def record(self, amount, reason='Safe driving recognition'):
        return PointTransaction.objects.create(
            driver=self.driver,
            sponsor=self.company,
            changed_by_user=self.sponsor_user,
            point_change=amount,
            reason=reason,
        )

    def test_new_driver_has_zero_point_balance(self):
        self.assertEqual(self.driver.point_balance_for(self.company), 0)

    def test_balance_is_sum_of_signed_transactions(self):
        self.record(100)
        self.record(-25, reason='Documented policy violation')
        self.record(10)

        self.assertEqual(self.driver.point_balance_for(self.company), 85)

    def test_transaction_retains_audit_context(self):
        entry = self.record(25)

        self.assertEqual(entry.driver, self.driver)
        self.assertEqual(entry.sponsor, self.company)
        self.assertEqual(entry.changed_by_user, self.sponsor_user)
        self.assertEqual(entry.reason, 'Safe driving recognition')
        self.assertIsNotNone(entry.changed_at)
        self.assertEqual(str(entry), 'Points Driver: +25 points')

    def test_zero_point_transaction_is_rejected_by_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.record(0)

    def test_ledger_protects_driver_and_sponsor_history(self):
        self.record(25)

        with self.assertRaises(ProtectedError):
            self.driver.delete()
        with self.assertRaises(ProtectedError):
            self.company.delete()

    def test_actor_can_be_removed_without_losing_history(self):
        entry = self.record(25)

        self.sponsor_user.delete()
        entry.refresh_from_db()

        self.assertIsNone(entry.changed_by_user)


class PointAdjustmentServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = SponsorCompany.objects.create(name='Palmetto Freight')
        cls.other_company = SponsorCompany.objects.create(name='Blue Ridge Logistics')
        cls.sponsor_user = get_user_model().objects.create_user(
            username='adjust.sponsor',
            password='ExamplePassword123!',
        )
        SponsorAccount.objects.create(user=cls.sponsor_user, company=cls.company)
        cls.other_sponsor_user = get_user_model().objects.create_user(
            username='other.sponsor',
            password='ExamplePassword123!',
        )
        SponsorAccount.objects.create(
            user=cls.other_sponsor_user,
            company=cls.other_company,
        )
        cls.driver_user = get_user_model().objects.create_user(
            username='adjust.driver',
            password='ExamplePassword123!',
        )
        cls.driver = create_driver(
            user=cls.driver_user,
            name='Adjustment Driver',
            sponsor=cls.company,
            status='approved',
        )
        cls.unassigned_user = get_user_model().objects.create_user(
            username='unassigned.driver',
            password='ExamplePassword123!',
        )
        cls.unassigned_driver = create_driver(
            user=cls.unassigned_user,
            name='Unassigned Driver',
            status='approved',
        )

    def adjust(self, amount=100, reason='Consistent safe driving', **overrides):
        values = {
            'driver': self.driver,
            'changed_by_user': self.sponsor_user,
            'point_change': amount,
            'reason': reason,
        }
        values.update(overrides)
        return adjust_driver_points(**values)

    def assert_adjustment_error(self, code, **kwargs):
        with self.assertRaises(PointAdjustmentError) as caught:
            self.adjust(**kwargs)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_award_creates_audited_transaction_and_returns_balance(self):
        result = self.adjust(100, '  Excellent   quarterly performance  ')

        self.assertEqual(result.balance, 100)
        self.assertEqual(result.transaction.point_change, 100)
        self.assertEqual(result.transaction.reason, 'Excellent quarterly performance')
        self.assertEqual(result.transaction.sponsor, self.company)
        self.assertEqual(result.transaction.changed_by_user, self.sponsor_user)

    def test_deduction_updates_balance_without_allowing_it_below_zero(self):
        self.adjust(100)

        result = self.adjust(-40, 'Documented safety violation')

        self.assertEqual(result.balance, 60)
        self.assertEqual(self.driver.point_balance_for(self.company), 60)
        self.assert_adjustment_error(
            'insufficient_points',
            amount=-61,
            reason='Another documented violation',
        )
        self.assertEqual(self.driver.point_balance_for(self.company), 60)

    def test_rejects_zero_noninteger_boolean_and_excessive_amounts(self):
        for amount, code in (
            (0, 'zero_amount'),
            ('10', 'invalid_amount'),
            (True, 'invalid_amount'),
            (MAX_POINT_ADJUSTMENT + 1, 'amount_too_large'),
            (-(MAX_POINT_ADJUSTMENT + 1), 'amount_too_large'),
        ):
            with self.subTest(amount=amount):
                self.assert_adjustment_error(code, amount=amount)

        self.assertFalse(PointTransaction.objects.exists())

    def test_requires_a_nonblank_reason(self):
        for reason in (None, '', ' \n\t '):
            with self.subTest(reason=reason):
                error = self.assert_adjustment_error(
                    'missing_reason',
                    reason=reason,
                )
                self.assertEqual(error.field, 'reason')

    def test_rejects_oversized_and_control_character_reasons(self):
        self.assert_adjustment_error('reason_too_long', reason='a' * 501)
        self.assert_adjustment_error('invalid_reason', reason='unsafe\x00reason')

    def test_rejects_sponsor_from_another_company(self):
        self.assert_adjustment_error(
            'driver_outside_company',
            changed_by_user=self.other_sponsor_user,
        )
        self.assertFalse(PointTransaction.objects.exists())

    def test_rejects_non_sponsor_and_inactive_sponsor_accounts(self):
        self.assert_adjustment_error(
            'not_sponsor',
            changed_by_user=self.driver_user,
        )
        self.sponsor_user.is_active = False
        self.sponsor_user.save(update_fields=['is_active'])
        self.assert_adjustment_error('not_sponsor')

    def test_rejects_unassigned_and_unknown_drivers(self):
        self.assert_adjustment_error(
            'driver_outside_company',
            driver=self.unassigned_driver,
        )
        self.assert_adjustment_error('driver_not_found', driver=999_999)

    def test_rejects_point_changes_for_pending_drivers(self):
        DriverSponsorMembership.objects.filter(driver=self.driver).update(status='pending')

        error = self.assert_adjustment_error('driver_not_approved')

        self.assertEqual(error.field, 'driver')
        self.assertFalse(PointTransaction.objects.exists())


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
@patch('accounts.services.notify.send_sms')
class PointChangeNotificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = SponsorCompany.objects.create(name='Palmetto Freight')
        cls.sponsor_user = get_user_model().objects.create_user(
            username='notify.sponsor',
            password='ExamplePassword123!',
        )
        SponsorAccount.objects.create(user=cls.sponsor_user, company=cls.company)
        cls.driver_user = get_user_model().objects.create_user(
            username='notify.driver',
            email='notify.driver@example.com',
            password='ExamplePassword123!',
        )
        cls.driver = create_driver(
            user=cls.driver_user,
            name='Notify Driver',
            sponsor=cls.company,
            status='approved',
            phone_number='+18645550100',
        )

    def adjust(self, amount, reason='Consistent safe driving'):
        mail.outbox = []
        with self.captureOnCommitCallbacks(execute=True):
            return adjust_driver_points(
                driver=self.driver,
                changed_by_user=self.sponsor_user,
                point_change=amount,
                reason=reason,
            )

    def set_preferences(self, **values):
        DriverNotificationPreferences.objects.update_or_create(driver=self.driver, defaults=values)

    def test_award_notifies_in_app_and_by_email_by_default(self, send_sms):
        self.adjust(150, 'Excellent quarterly performance')

        notification = Notification.objects.get(user=self.driver.user)
        self.assertIn('added 150 points', notification.message)
        self.assertIn('Reason: Excellent quarterly performance.', notification.message)
        self.assertIn('Your balance is now 150 points.', notification.message)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['notify.driver@example.com'])
        self.assertEqual(mail.outbox[0].subject, 'Points added to your Good Driver account')
        self.assertEqual(mail.outbox[0].body, notification.message)
        send_sms.assert_not_called()

    def test_deduction_notifies_with_remaining_balance_by_default(self, send_sms):
        self.adjust(100)

        self.adjust(-1, 'Late delivery')

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, 'Points removed from your Good Driver account')
        self.assertIn('removed 1 point from', mail.outbox[0].body)
        self.assertIn('Reason: Late delivery.', mail.outbox[0].body)
        self.assertIn('Your balance is now 99 points.', mail.outbox[0].body)

    def test_disabled_added_alerts_still_send_removed_alerts(self, send_sms):
        self.set_preferences(points_added_enabled=False)

        self.adjust(100)
        self.assertFalse(Notification.objects.exists())
        self.assertEqual(len(mail.outbox), 0)

        self.adjust(-10)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)

    def test_disabled_removed_alerts_still_send_added_alerts(self, send_sms):
        self.set_preferences(points_removed_enabled=False)

        self.adjust(100)
        self.assertEqual(len(mail.outbox), 1)

        self.adjust(-10)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 0)

    def test_text_only_delivery(self, send_sms):
        self.set_preferences(email_enabled=False, sms_enabled=True)

        self.adjust(25)

        self.assertEqual(len(mail.outbox), 0)
        send_sms.assert_called_once()
        phone_number, message = send_sms.call_args.args
        self.assertEqual(phone_number, '+18645550100')
        self.assertIn('Your balance is now 25 points.', message)

    def test_text_needs_a_phone_number(self, send_sms):
        self.set_preferences(sms_enabled=True)
        Driver.objects.filter(pk=self.driver.pk).update(phone_number='')

        self.adjust(25)

        send_sms.assert_not_called()
        self.assertEqual(len(mail.outbox), 1)

    def test_failed_email_still_sends_text_and_keeps_adjustment(self, send_sms):
        self.set_preferences(sms_enabled=True)

        with patch('accounts.services.notify.EmailMessage.send', side_effect=OSError):
            result = self.adjust(25)

        self.assertEqual(result.balance, 25)
        self.assertEqual(self.driver.point_balance_for(self.company), 25)
        send_sms.assert_called_once()

    def test_rejected_adjustment_sends_nothing(self, send_sms):
        with self.assertRaises(PointAdjustmentError):
            self.adjust(-5)

        self.assertFalse(Notification.objects.exists())
        self.assertEqual(len(mail.outbox), 0)
        send_sms.assert_not_called()


class PointAdjustmentAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = SponsorCompany.objects.create(name='API Freight')
        cls.other_company = SponsorCompany.objects.create(name='Other Freight')
        cls.sponsor_user = get_user_model().objects.create_user(
            username='api.sponsor',
            password='ExamplePassword123!',
        )
        SponsorAccount.objects.create(user=cls.sponsor_user, company=cls.company)
        enroll_totp(cls.sponsor_user)
        cls.unenrolled_sponsor = get_user_model().objects.create_user(
            username='unenrolled.sponsor',
            password='ExamplePassword123!',
        )
        SponsorAccount.objects.create(
            user=cls.unenrolled_sponsor,
            company=cls.company,
        )
        cls.driver_user = get_user_model().objects.create_user(
            username='api.driver',
            password='ExamplePassword123!',
        )
        cls.driver = create_driver(
            user=cls.driver_user,
            name='API Driver',
            sponsor=cls.company,
            status='approved',
        )
        cls.other_driver_user = get_user_model().objects.create_user(
            username='outside.driver',
            password='ExamplePassword123!',
        )
        cls.other_driver = create_driver(
            user=cls.other_driver_user,
            name='Outside Driver',
            sponsor=cls.other_company,
            status='approved',
        )

    def points_url(self, driver=None):
        return reverse('driver-points', kwargs={'pk': (driver or self.driver).pk})

    def post(self, data, user=None, driver=None):
        self.client.force_authenticate(user or self.sponsor_user)
        return self.client.post(self.points_url(driver), data, format='json')

    def test_sponsor_can_award_and_deduct_points(self):
        award = self.post({'point_change': 100, 'reason': 'Excellent safety record'})
        deduction = self.post({'point_change': -25, 'reason': 'Documented violation'})

        self.assertEqual(award.status_code, status.HTTP_201_CREATED)
        self.assertEqual(award.data['balance'], 100)
        self.assertEqual(award.data['transaction']['point_change'], 100)
        self.assertEqual(award.data['transaction']['changed_by_user'], self.sponsor_user.id)
        self.assertEqual(deduction.status_code, status.HTTP_201_CREATED)
        self.assertEqual(deduction.data['balance'], 75)
        self.assertEqual(PointTransaction.objects.count(), 2)

    def test_rejects_missing_blank_and_oversized_reasons(self):
        for data in (
            {'point_change': 10},
            {'point_change': 10, 'reason': '   '},
            {'point_change': 10, 'reason': 'a' * 501},
        ):
            with self.subTest(data=data):
                response = self.post(data)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn('reason', response.data)

    def test_rejects_invalid_and_excessive_adjustments(self):
        for value in (0, 1_000_001, -1):
            with self.subTest(value=value):
                response = self.post(
                    {
                        'point_change': value,
                        'reason': 'Adjustment reason',
                    }
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn('point_change', response.data)

    def test_other_company_driver_is_not_visible_to_sponsor(self):
        response = self.post(
            {'point_change': 10, 'reason': 'Should not be allowed'},
            driver=self.other_driver,
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(PointTransaction.objects.exists())

    def test_driver_and_anonymous_user_cannot_adjust_points(self):
        driver_response = self.post(
            {'point_change': 10, 'reason': 'Not authorized'},
            user=self.driver_user,
        )
        self.client.force_authenticate(user=None)
        anonymous_response = self.client.post(
            self.points_url(),
            {'point_change': 10, 'reason': 'Not authorized'},
            format='json',
        )

        self.assertEqual(driver_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(anonymous_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(PointTransaction.objects.exists())

    def test_sponsor_must_enroll_mfa_before_adjusting_points(self):
        response = self.post(
            {'point_change': 10, 'reason': 'Not enrolled'},
            user=self.unenrolled_sponsor,
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(PointTransaction.objects.exists())

    def test_sponsor_api_exposes_only_its_own_calculated_balance(self):
        PointTransaction.objects.create(
            driver=self.driver,
            sponsor=self.company,
            changed_by_user=self.sponsor_user,
            point_change=80,
            reason='Initial award',
        )
        PointTransaction.objects.create(
            driver=self.driver,
            sponsor=self.company,
            changed_by_user=self.sponsor_user,
            point_change=-15,
            reason='Adjustment',
        )
        # Points from another sponsor are never added to this sponsor's view.
        add_membership(self.driver, self.other_company)
        PointTransaction.objects.create(
            driver=self.driver,
            sponsor=self.other_company,
            point_change=1000,
            reason='Other sponsor award',
        )
        self.client.force_authenticate(self.sponsor_user)

        response = self.client.get(reverse('driver-detail', kwargs={'pk': self.driver.pk}))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['point_balance'], 65)


class SponsorPointLimitTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        PointAdjustmentAPITests.setUpTestData.__func__(cls)
        cls.company.min_points_per_transaction = 10
        cls.company.max_points_per_transaction = 200
        cls.company.save()

    def post(self, point_change):
        self.client.force_authenticate(self.sponsor_user)
        return self.client.post(
            reverse('driver-points', kwargs={'pk': self.driver.pk}),
            {'point_change': point_change, 'reason': 'Within limits check'},
            format='json',
        )

    def test_awards_and_deductions_must_stay_within_the_sponsor_limits(self):
        self.assertEqual(self.post(200).status_code, status.HTTP_201_CREATED)
        self.assertEqual(self.post(-10).status_code, status.HTTP_201_CREATED)
        for value in (9, 201, -5, -201):
            with self.subTest(value=value):
                response = self.post(value)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn('point_change', response.data)
        self.assertEqual(self.driver.point_balance_for(self.company.pk), 190)

    def test_service_reports_which_limit_was_broken(self):
        for value, code in ((5, 'amount_below_minimum'), (500, 'amount_above_maximum')):
            with self.subTest(value=value), self.assertRaises(PointAdjustmentError) as caught:
                adjust_driver_points(
                    driver=self.driver,
                    changed_by_user=self.sponsor_user,
                    point_change=value,
                    reason='Limit check',
                )
            self.assertEqual(caught.exception.code, code)

    def test_other_sponsors_limits_do_not_apply(self):
        sponsor = get_user_model().objects.create_user(username='other.limits')
        SponsorAccount.objects.create(user=sponsor, company=self.other_company)
        result = adjust_driver_points(
            driver=self.other_driver,
            changed_by_user=sponsor,
            point_change=5000,
            reason='No limits here',
        )
        self.assertEqual(result.balance, 5000)

    def test_driver_detail_exposes_the_limits(self):
        self.client.force_authenticate(self.sponsor_user)
        response = self.client.get(reverse('driver-detail', kwargs={'pk': self.driver.pk}))
        self.assertEqual(response.data['point_limits'], {'min': 10, 'max': 200})

    def test_behaviors_must_fit_the_limits(self):
        self.client.force_authenticate(self.sponsor_user)
        url = reverse('point-behaviors')
        too_big = self.client.post(
            url, {'kind': 'good', 'description': 'Huge bonus', 'point_value': 500}, format='json'
        )
        fits = self.client.post(
            url, {'kind': 'good', 'description': 'Safe week', 'point_value': 50}, format='json'
        )
        self.assertEqual(too_big.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('point_value', too_big.data)
        self.assertEqual(fits.status_code, status.HTTP_201_CREATED)


class PointTimelineAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        PointAdjustmentAPITests.setUpTestData.__func__(cls)

    def timeline(self, user=None, driver=None):
        self.client.force_authenticate(user or self.sponsor_user)
        return self.client.get(
            reverse('driver-points-timeline', kwargs={'pk': (driver or self.driver).pk})
        )

    def record(self, amount, sponsor=None):
        return PointTransaction.objects.create(
            driver=self.driver,
            sponsor=sponsor or self.company,
            changed_by_user=self.sponsor_user,
            point_change=amount,
            reason='Timeline entry',
        )

    def test_returns_running_balance_oldest_first(self):
        self.record(100)
        self.record(-30)
        self.record(50)

        response = self.timeline()

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([p['balance'] for p in response.data['points']], [100, 70, 120])
        self.assertEqual([p['point_change'] for p in response.data['points']], [100, -30, 50])
        self.assertEqual(response.data['balance'], 120)

    def test_excludes_other_sponsors_and_undone_changes(self):
        add_membership(self.driver, self.other_company)
        self.record(40)
        self.record(999, sponsor=self.other_company)
        undone = self.record(25)
        PointTransaction.all_objects.filter(pk=undone.pk).update(
            undone_at=undone.changed_at, undone_by_user=self.sponsor_user
        )

        response = self.timeline()

        self.assertEqual([p['balance'] for p in response.data['points']], [40])

    def test_empty_history_and_scoping(self):
        self.assertEqual(self.timeline().data, {'points': [], 'balance': 0})
        self.assertEqual(
            self.timeline(driver=self.other_driver).status_code, status.HTTP_404_NOT_FOUND
        )
        self.assertEqual(
            self.timeline(user=self.driver_user).status_code, status.HTTP_403_FORBIDDEN
        )


class DriverViewSetMFAGateTests(APITestCase):
    """The MFAEnrolled permission (accounts/permissions.py) applied to this
    viewset should block sponsors until they enroll, and block a driver only
    when their sponsor company has opted every driver into required MFA.
    """

    @classmethod
    def setUpTestData(cls):
        cls.company = SponsorCompany.objects.create(name='Acme Co')
        cls.sponsor_user = get_user_model().objects.create_user(
            username='fleet.sponsor', password='ExamplePassword123!'
        )
        SponsorAccount.objects.create(user=cls.sponsor_user, company=cls.company)
        cls.driver_user = get_user_model().objects.create_user(
            username='fleet.driver', password='ExamplePassword123!'
        )
        cls.driver = create_driver(
            user=cls.driver_user, name='Fleet Driver', sponsor=cls.company
        )

    def test_sponsor_blocked_from_managing_drivers_until_enrolled(self):
        self.client.force_authenticate(self.sponsor_user)

        before = self.client.get(reverse('driver-list'))
        self.assertEqual(before.status_code, status.HTTP_403_FORBIDDEN)

        enroll_totp(self.sponsor_user)

        after = self.client.get(reverse('driver-list'))
        self.assertEqual(after.status_code, status.HTTP_200_OK)

    def test_driver_only_blocked_when_companys_mfa_is_required(self):
        self.client.force_authenticate(self.driver_user)

        # Not required yet: the driver can see their own point history.
        response = self.client.get(reverse('point-history'))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        self.company.driver_mfa_required = True
        self.company.save(update_fields=['driver_mfa_required'])

        blocked = self.client.get(reverse('point-history'))
        self.assertEqual(blocked.status_code, status.HTTP_403_FORBIDDEN)

        enroll_totp(self.driver_user)

        allowed = self.client.get(reverse('point-history'))
        self.assertEqual(allowed.status_code, status.HTTP_200_OK)


class RoleScopedDriverTestData(APITestCase):
    """Two companies, one sponsor each, an admin, and drivers in each state."""

    @classmethod
    def setUpTestData(cls):
        cls.company = SponsorCompany.objects.create(name='Scope Freight')
        cls.other_company = SponsorCompany.objects.create(name='Elsewhere Freight')
        cls.admin_user = get_user_model().objects.create_user(
            username='scope.admin',
            password='ExamplePassword123!',
            is_staff=True,
        )
        enroll_totp(cls.admin_user)
        cls.sponsor_user = get_user_model().objects.create_user(
            username='scope.sponsor',
            password='ExamplePassword123!',
            first_name='Pat',
            last_name='Sponsor',
        )
        SponsorAccount.objects.create(user=cls.sponsor_user, company=cls.company)
        enroll_totp(cls.sponsor_user)
        cls.other_sponsor_user = get_user_model().objects.create_user(
            username='elsewhere.sponsor',
            password='ExamplePassword123!',
        )
        SponsorAccount.objects.create(user=cls.other_sponsor_user, company=cls.other_company)
        enroll_totp(cls.other_sponsor_user)

        def make_driver(username, name, company, status_value):
            user = get_user_model().objects.create_user(
                username=username, password='ExamplePassword123!'
            )
            return create_driver(user=user, name=name, sponsor=company, status=status_value)

        cls.approved = make_driver('scope.approved', 'Avery Approved', cls.company, 'approved')
        cls.pending = make_driver('scope.pending', 'Blake Pending', cls.company, 'pending')
        cls.outsider = make_driver(
            'scope.outsider', 'Casey Outsider', cls.other_company, 'approved'
        )
        for driver, company, change, reason in (
            (cls.approved, cls.company, 50, 'Clean inspection'),
            (cls.approved, cls.company, -10, 'Late log'),
            (cls.outsider, cls.other_company, 30, 'Other company award'),
        ):
            PointTransaction.objects.create(
                driver=driver,
                sponsor=company,
                changed_by_user=cls.sponsor_user
                if company == cls.company
                else cls.other_sponsor_user,
                point_change=change,
                reason=reason,
            )


class AdminDriverApiTests(RoleScopedDriverTestData):
    def test_admins_get_no_drivers_and_cannot_change_them(self):
        self.client.force_authenticate(self.admin_user)

        self.assertEqual(
            self.client.get(reverse('driver-list')).status_code, status.HTTP_403_FORBIDDEN
        )
        detail_url = reverse('driver-detail', kwargs={'pk': self.approved.pk})
        self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.patch(detail_url, {'status': 'pending'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_driver_list_includes_sponsor_name(self):
        self.client.force_authenticate(self.sponsor_user)

        response = self.client.get(reverse('driver-list'))
        names = {row['name']: row['sponsor_name'] for row in response.data}
        usernames = {row['name']: row['username'] for row in response.data}

        self.assertEqual(
            names, {'Avery Approved': 'Scope Freight', 'Blake Pending': 'Scope Freight'}
        )
        self.assertEqual(
            usernames,
            {
                'Avery Approved': 'scope.approved',
                'Blake Pending': 'scope.pending',
            },
        )


class DriverLinkTests(RoleScopedDriverTestData):
    def link(self, username, user=None):
        self.client.force_authenticate(user or self.sponsor_user)
        return self.client.post(
            reverse('driver-link'),
            {'username': username},
            format='json',
        )

    def test_links_unassigned_driver_case_insensitively_as_pending(self):
        user = get_user_model().objects.create_user(
            username='Available.Driver',
            password='ExamplePassword123!',
        )
        driver = create_driver(
            user=user,
            name='Available Driver',
            status='approved',
        )

        response = self.link('available.driver')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(membership_status(driver, self.company), 'pending')
        self.assertEqual(response.data['username'], 'Available.Driver')
        self.assertEqual(response.data['status'], 'pending')

    def test_new_application_notifies_sponsor_accounts_in_the_company(self):
        from accounts.models import Notification

        teammate = get_user_model().objects.create_user(
            username='scope.sponsor.teammate',
            password='ExamplePassword123!',
        )
        SponsorAccount.objects.create(user=teammate, company=self.company)
        applicant_user = get_user_model().objects.create_user(
            username='new.applicant',
            password='ExamplePassword123!',
        )
        applicant = create_driver(user=applicant_user, name='New Applicant')

        with self.captureOnCommitCallbacks(execute=True):
            response = self.link(applicant.user.username)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        for sponsor_user in (self.sponsor_user, teammate):
            notification = Notification.objects.get(
                user=sponsor_user,
                category=Notification.DRIVER_APPLICATION,
            )
            self.assertIn('New Applicant', notification.message)
        self.assertFalse(
            Notification.objects.filter(
                user=self.other_sponsor_user,
                category=Notification.DRIVER_APPLICATION,
            ).exists()
        )

    def test_does_not_reset_driver_already_linked_to_same_company(self):
        response = self.link(self.approved.user.username)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('already linked to your organization', response.data['detail'])
        self.assertEqual(membership_status(self.approved, self.company), 'approved')

    def test_driver_of_another_company_can_be_invited_without_revealing_it(self):
        response = self.link(self.outsider.user.username)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        # The invite is a pending application with this sponsor only.
        self.assertEqual(membership_status(self.outsider, self.company), 'pending')
        self.assertEqual(membership_status(self.outsider, self.other_company), 'approved')
        # The response shows only this sponsor's view of the driver.
        self.assertEqual(response.data['sponsor_name'], 'Scope Freight')
        self.assertEqual(response.data['status'], 'pending')
        self.assertEqual(response.data['point_balance'], 0)
        self.assertNotIn('Elsewhere', str(response.data))

    def test_a_rejected_driver_can_be_invited_again(self):
        DriverSponsorMembership.objects.filter(driver=self.pending).update(status='rejected')

        response = self.link(self.pending.user.username)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(membership_status(self.pending, self.company), 'pending')
        self.assertEqual(DriverSponsorMembership.objects.filter(driver=self.pending).count(), 1)

    def test_unknown_blank_and_non_sponsor_link_requests_are_rejected(self):
        self.assertEqual(self.link('').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.link('does.not.exist').status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.link('scope.outsider', user=self.pending.user).status_code,
            status.HTTP_403_FORBIDDEN,
        )


class DriverApiMutationTests(RoleScopedDriverTestData):
    def test_generic_create_update_and_delete_routes_are_disabled(self):
        self.client.force_authenticate(self.sponsor_user)
        detail_url = reverse('driver-detail', kwargs={'pk': self.pending.pk})

        responses = (
            self.client.post(reverse('driver-list'), {'name': 'Injected Driver'}, format='json'),
            self.client.patch(detail_url, {'status': 'approved'}, format='json'),
            self.client.delete(detail_url),
        )

        self.assertTrue(
            all(
                response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED for response in responses
            )
        )
        self.assertEqual(membership_status(self.pending, self.company), 'pending')

    def test_sponsor_uses_the_explicit_approve_action(self):
        self.client.force_authenticate(self.sponsor_user)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse('driver-approve', kwargs={'pk': self.pending.pk})
            )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'approved')
        self.assertEqual(membership_status(self.pending, self.company), 'approved')
        record = DriverStatusChange.objects.get(driver=self.pending)
        self.assertEqual(
            (record.action, record.sponsor, record.changed_by_user),
            (DriverStatusChange.APPROVED, self.company, self.sponsor_user),
        )
        notification = Notification.objects.get(user=self.pending.user)
        self.assertIn('Scope Freight approved your application', notification.message)

    def test_approving_an_unknown_or_outside_driver_is_a_404(self):
        self.client.force_authenticate(self.sponsor_user)

        for pk in (self.outsider.pk, 999_999):
            with self.subTest(pk=pk):
                response = self.client.post(reverse('driver-approve', kwargs={'pk': pk}))
                self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_a_pending_drivers_company_still_names_the_sponsor_applied_to(self):
        from accounts.services import get_public_user

        add_membership(self.pending, self.other_company, 'rejected')

        self.assertEqual(get_public_user(self.pending.user)['company'], 'Scope Freight')
        add_membership(self.approved, self.other_company, 'pending')
        # Approved sponsors are listed before pending applications.
        self.assertEqual(
            get_public_user(self.approved.user)['company'], 'Scope Freight, Elsewhere Freight'
        )

    def test_approving_an_approved_driver_changes_nothing(self):
        self.client.force_authenticate(self.sponsor_user)

        response = self.client.post(reverse('driver-approve', kwargs={'pk': self.approved.pk}))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(DriverStatusChange.objects.exists())

    def test_driver_cannot_approve_themselves(self):
        self.client.force_authenticate(self.pending.user)

        response = self.client.post(reverse('driver-approve', kwargs={'pk': self.pending.pk}))

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(membership_status(self.pending, self.company), 'pending')


class DriverRemovalTests(RoleScopedDriverTestData):
    def remove(self, driver, data, user=None):
        self.client.force_authenticate(user or self.sponsor_user)
        return self.client.post(
            reverse('driver-remove', kwargs={'pk': driver.pk}), data, format='json'
        )

    def test_rejecting_a_pending_driver_records_the_audited_reason(self):
        response = self.remove(self.pending, {'reason': '  Missing   CDL details '})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['action'], 'rejected')
        self.assertEqual(membership_status(self.pending, self.company), 'rejected')
        record = DriverStatusChange.objects.get(driver=self.pending)
        self.assertEqual(record.reason, 'Missing CDL details')
        self.assertEqual(record.sponsor, self.company)
        self.assertEqual(record.changed_by_user, self.sponsor_user)

    def test_dropping_an_approved_driver_keeps_their_point_history(self):
        response = self.remove(self.approved, {'reason': 'Left the company'})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['action'], 'dropped')
        self.assertEqual(membership_status(self.approved, self.company), 'dropped')
        self.assertEqual(self.approved.point_balance_for(self.company), 40)
        self.assertEqual(self.approved.point_transactions.count(), 2)

    def test_a_reason_is_required_and_nothing_changes_without_one(self):
        for data in ({}, {'reason': '   '}, {'reason': 'a' * 501}, {'reason': 'bad\x00reason'}):
            with self.subTest(data=data):
                response = self.remove(self.pending, data)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn('reason', response.data)
        self.assertEqual(membership_status(self.pending, self.company), 'pending')
        self.assertFalse(DriverStatusChange.objects.exists())

    def test_only_the_drivers_own_sponsor_can_remove_them(self):
        self.assertEqual(
            self.remove(
                self.pending, {'reason': 'Not ours'}, user=self.other_sponsor_user
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.remove(
                self.pending, {'reason': 'Admin attempt'}, user=self.admin_user
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.remove(self.pending, {'reason': 'Self'}, user=self.pending.user).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(membership_status(self.pending, self.company), 'pending')

    def test_a_removed_driver_disappears_from_the_sponsors_list(self):
        self.remove(self.pending, {'reason': 'Missing CDL details'})

        names = [row['name'] for row in self.client.get(reverse('driver-list')).data]

        self.assertEqual(names, ['Avery Approved'])


@patch('accounts.services.notify.send_sms')
class DriverRemovalNotificationTests(RoleScopedDriverTestData):
    """Being dropped or rejected is a required notice the driver cannot turn off."""

    def setUp(self):
        for driver in (self.approved, self.pending):
            driver.user.email = f'{driver.user.username}@example.com'
            driver.user.save(update_fields=['email'])

    def remove(self, driver, reason):
        self.client.force_authenticate(self.sponsor_user)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                reverse('driver-remove', kwargs={'pk': driver.pk}),
                {'reason': reason},
                format='json',
            )

    def test_drop_is_announced_in_app_and_by_email(self, send_sms):
        self.remove(self.approved, 'Left the company')

        notification = Notification.objects.get(user=self.approved.user)
        self.assertEqual(notification.category, Notification.SPONSOR_DROPPED)
        self.assertIn('Scope Freight removed you', notification.message)
        self.assertIn('Reason: Left the company.', notification.message)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['scope.approved@example.com'])
        send_sms.assert_not_called()

    def test_drop_is_emailed_even_with_every_optional_alert_turned_off(self, send_sms):
        DriverNotificationPreferences.objects.create(
            driver=self.approved,
            points_added_enabled=False,
            points_removed_enabled=False,
            email_enabled=False,
        )

        self.remove(self.approved, 'Left the company')

        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(Notification.objects.filter(user=self.approved.user).exists())

    def test_drop_is_also_texted_when_texts_are_on(self, send_sms):
        self.approved.phone_number = '+18645550100'
        self.approved.save(update_fields=['phone_number'])
        DriverNotificationPreferences.objects.create(driver=self.approved, sms_enabled=True)

        self.remove(self.approved, 'Left the company')

        send_sms.assert_called_once()
        self.assertEqual(send_sms.call_args.args[0], '+18645550100')

    def test_rejected_application_is_announced(self, send_sms):
        self.remove(self.pending, 'Missing CDL details')

        notification = Notification.objects.get(user=self.pending.user)
        self.assertIn('declined your application', notification.message)
        self.assertIn('declined', mail.outbox[0].subject)

    def test_failed_removal_sends_nothing(self, send_sms):
        self.remove(self.approved, '   ')

        self.assertFalse(Notification.objects.exists())
        self.assertEqual(mail.outbox, [])

    def test_email_failure_still_records_the_in_app_notice(self, send_sms):
        with patch('accounts.services.notify.EmailMessage.send', side_effect=OSError):
            self.remove(self.approved, 'Left the company')

        self.assertTrue(Notification.objects.filter(user=self.approved.user).exists())


class MultiSponsorIndependenceTests(RoleScopedDriverTestData):
    """One sponsor's decisions never change a driver's standing with another."""

    def setUp(self):
        # Avery is approved by both companies, with separate balances.
        add_membership(self.approved, self.other_company)
        PointTransaction.objects.create(
            driver=self.approved,
            sponsor=self.other_company,
            changed_by_user=self.other_sponsor_user,
            point_change=500,
            reason='Elsewhere award',
        )

    def act(self, user, name, driver, data=None):
        self.client.force_authenticate(user)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(
                reverse(f'driver-{name}', kwargs={'pk': driver.pk}), data or {}, format='json'
            )

    def test_dropping_by_one_sponsor_keeps_the_other_membership_and_points(self):
        response = self.act(self.sponsor_user, 'remove', self.approved, {'reason': 'Left'})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(membership_status(self.approved, self.company), 'dropped')
        self.assertEqual(membership_status(self.approved, self.other_company), 'approved')
        self.assertEqual(self.approved.point_balance_for(self.other_company), 500)
        self.client.force_authenticate(self.other_sponsor_user)
        detail = self.client.get(reverse('driver-detail', kwargs={'pk': self.approved.pk}))
        self.assertEqual((detail.data['status'], detail.data['point_balance']), ('approved', 500))

    def test_rejecting_or_approving_one_application_leaves_the_other_pending(self):
        add_membership(self.pending, self.other_company, 'pending')

        self.act(self.sponsor_user, 'remove', self.pending, {'reason': 'No CDL'})
        self.assertEqual(membership_status(self.pending, self.company), 'rejected')
        self.assertEqual(membership_status(self.pending, self.other_company), 'pending')

        self.act(self.other_sponsor_user, 'approve', self.pending)
        self.assertEqual(membership_status(self.pending, self.company), 'rejected')
        self.assertEqual(membership_status(self.pending, self.other_company), 'approved')

    def test_each_sponsor_sees_only_its_own_status_and_balance(self):
        for user, sponsor_name, balance in (
            (self.sponsor_user, 'Scope Freight', 40),
            (self.other_sponsor_user, 'Elsewhere Freight', 500),
        ):
            with self.subTest(sponsor=sponsor_name):
                self.client.force_authenticate(user)
                response = self.client.get(
                    reverse('driver-detail', kwargs={'pk': self.approved.pk})
                )
                self.assertEqual(response.data['sponsor_name'], sponsor_name)
                self.assertEqual(response.data['point_balance'], balance)
                other = 'Elsewhere' if sponsor_name == 'Scope Freight' else 'Scope'
                self.assertNotIn(other, str(response.data))

    def test_points_from_one_sponsor_never_cover_a_deduction_for_another(self):
        with self.assertRaises(PointAdjustmentError) as error:
            adjust_driver_points(
                driver=self.approved,
                changed_by_user=self.sponsor_user,
                point_change=-100,
                reason='Too much',
            )

        self.assertEqual(error.exception.code, 'insufficient_points')
        self.assertEqual(self.approved.point_balance_for(self.company), 40)
        self.assertEqual(self.approved.point_balance_for(self.other_company), 500)

    def test_an_active_application_cannot_be_duplicated(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            DriverSponsorMembership.objects.create(
                driver=self.approved, sponsor=self.company, status='pending'
            )


@patch('accounts.services.notify.send_sms')
class SponsorDriverAlertTests(RoleScopedDriverTestData):
    """Sponsors choose which drivers' point changes they want to hear about."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.watcher_user = get_user_model().objects.create_user(
            username='scope.watcher',
            password='ExamplePassword123!',
            email='watcher@example.com',
        )
        cls.watcher = SponsorAccount.objects.create(user=cls.watcher_user, company=cls.company)
        enroll_totp(cls.watcher_user)

    def alerts_url(self, driver):
        return reverse('driver-alerts', kwargs={'pk': driver.pk})

    def subscribe(self, sponsor_account, driver, **choices):
        return SponsorDriverAlert.objects.create(
            sponsor_account=sponsor_account, driver=driver, **choices
        )

    def adjust(self, amount, by=None, driver=None):
        with self.captureOnCommitCallbacks(execute=True):
            adjust_driver_points(
                driver=driver or self.approved,
                changed_by_user=by or self.sponsor_user,
                point_change=amount,
                reason='Clean inspection',
            )

    def watcher_alerts(self):
        return Notification.objects.filter(
            user=self.watcher_user, category=Notification.DRIVER_POINTS
        )

    def test_alerts_are_off_until_a_sponsor_turns_them_on(self, send_sms):
        self.client.force_authenticate(self.watcher_user)

        response = self.client.get(self.alerts_url(self.approved))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, {'on_points_added': False, 'on_points_removed': False})
        self.assertFalse(SponsorDriverAlert.objects.exists())

    def test_sponsor_can_turn_alerts_on_for_one_driver(self, send_sms):
        self.client.force_authenticate(self.watcher_user)

        response = self.client.patch(
            self.alerts_url(self.approved), {'on_points_added': True}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, {'on_points_added': True, 'on_points_removed': False})
        alert = SponsorDriverAlert.objects.get(sponsor_account=self.watcher, driver=self.approved)
        self.assertTrue(alert.on_points_added)

    def test_point_gain_alerts_subscribed_sponsor_in_app(self, send_sms):
        self.subscribe(self.watcher, self.approved, on_points_added=True)

        self.adjust(25)

        alert = self.watcher_alerts().get()
        self.assertIn('Avery Approved gained 25 points', alert.message)
        self.assertIn('Reason: Clean inspection.', alert.message)
        self.assertIn('Changed by Pat Sponsor.', alert.message)
        # Email is off by default.
        self.assertEqual(mail.outbox, [])

    def test_each_direction_is_chosen_separately(self, send_sms):
        self.subscribe(self.watcher, self.approved, on_points_added=True)

        self.adjust(-5)
        self.assertFalse(self.watcher_alerts().exists())

        SponsorDriverAlert.objects.update(on_points_removed=True)
        self.adjust(-5)
        self.assertIn('lost 5 points', self.watcher_alerts().get().message)

    def test_email_is_sent_when_the_sponsor_turned_it_on(self, send_sms):
        self.subscribe(self.watcher, self.approved, on_points_added=True)
        SponsorNotificationPreferences.objects.create(
            sponsor_account=self.watcher, email_enabled=True
        )

        self.adjust(25)

        sponsor_mail = [m for m in mail.outbox if m.to == ['watcher@example.com']]
        self.assertEqual(len(sponsor_mail), 1)
        self.assertIn('Avery Approved gained points', sponsor_mail[0].subject)

    def test_the_sponsor_who_made_the_change_is_alerted_too(self, send_sms):
        self.subscribe(self.watcher, self.approved, on_points_added=True)

        self.adjust(25, by=self.watcher_user)

        self.assertIn('Changed by scope.watcher.', self.watcher_alerts().get().message)

    def test_a_failing_driver_alert_still_alerts_sponsors(self, send_sms):
        self.subscribe(self.watcher, self.approved, on_points_added=True)

        with patch('drivers.services.points.notify_point_change', side_effect=RuntimeError):
            self.adjust(25)

        self.assertTrue(self.watcher_alerts().exists())

    def test_sponsors_who_did_not_subscribe_or_follow_other_drivers_hear_nothing(self, send_sms):
        self.subscribe(self.watcher, self.pending, on_points_added=True)

        self.adjust(25)

        self.assertFalse(self.watcher_alerts().exists())

    def test_sponsor_who_moved_organizations_is_not_alerted(self, send_sms):
        self.subscribe(self.watcher, self.approved, on_points_added=True)
        self.watcher.company = self.other_company
        self.watcher.save(update_fields=['company'])

        self.adjust(25)

        self.assertFalse(self.watcher_alerts().exists())

    def test_dropping_a_driver_removes_alerts_about_them(self, send_sms):
        self.subscribe(self.watcher, self.approved, on_points_added=True)
        self.client.force_authenticate(self.sponsor_user)

        self.client.post(
            reverse('driver-remove', kwargs={'pk': self.approved.pk}),
            {'reason': 'Left the company'},
            format='json',
        )

        self.assertFalse(SponsorDriverAlert.objects.exists())

    def test_other_organizations_and_drivers_cannot_use_alerts(self, send_sms):
        self.client.force_authenticate(self.other_sponsor_user)
        self.assertEqual(
            self.client.get(self.alerts_url(self.approved)).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.patch(
                self.alerts_url(self.approved), {'on_points_added': True}, format='json'
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        for user in (self.approved.user, self.admin_user):
            self.client.force_authenticate(user)
            self.assertEqual(
                self.client.get(self.alerts_url(self.approved)).status_code,
                status.HTTP_403_FORBIDDEN,
            )
        self.assertFalse(SponsorDriverAlert.objects.exists())


class DriverAlertSettingsViewTests(RoleScopedDriverTestData):
    """Sponsors can see, but not change, which alerts their drivers turned on."""

    def url(self, driver):
        return reverse('driver-alert-settings', kwargs={'pk': driver.pk})

    def test_sponsor_sees_driver_settings_and_always_on_alerts(self):
        DriverNotificationPreferences.objects.create(
            driver=self.approved, points_removed_enabled=False, sms_enabled=True
        )
        self.client.force_authenticate(self.sponsor_user)

        response = self.client.get(self.url(self.approved))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response.data,
            {
                'points_added_enabled': True,
                'points_removed_enabled': False,
                'new_products_enabled': True,
                'reward_purchase_enabled': True,
                'email_enabled': True,
                'sms_enabled': True,
                'always_on': ['sponsor_dropped', 'security'],
            },
        )

    def test_settings_are_read_only_for_sponsors(self):
        self.client.force_authenticate(self.sponsor_user)

        response = self.client.patch(
            self.url(self.approved), {'points_added_enabled': False}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_other_organizations_drivers_and_admins_cannot_read_settings(self):
        self.client.force_authenticate(self.other_sponsor_user)
        self.assertEqual(
            self.client.get(self.url(self.approved)).status_code, status.HTTP_404_NOT_FOUND
        )
        for user in (self.approved.user, self.admin_user):
            self.client.force_authenticate(user)
            self.assertEqual(
                self.client.get(self.url(self.approved)).status_code, status.HTTP_403_FORBIDDEN
            )


class SponsorOnlyActionTests(RoleScopedDriverTestData):
    """Every sponsor action refuses every caller that is not a sponsor account."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # A staff user who also has a sponsor relation is still an admin.
        cls.staff_sponsor_user = get_user_model().objects.create_user(
            username='staff.sponsor',
            password='ExamplePassword123!',
            is_staff=True,
        )
        SponsorAccount.objects.create(user=cls.staff_sponsor_user, company=cls.company)
        enroll_totp(cls.staff_sponsor_user)
        unassigned = get_user_model().objects.create_user(
            username='scope.unassigned',
            password='ExamplePassword123!',
        )
        create_driver(user=unassigned, name='Dana Unassigned', status='approved')

    def sponsor_requests(self):
        return {
            'points': (
                reverse('driver-points', kwargs={'pk': self.approved.pk}),
                {'point_change': 10, 'reason': 'Not authorized'},
            ),
            'approve': (reverse('driver-approve', kwargs={'pk': self.pending.pk}), {}),
            'remove': (
                reverse('driver-remove', kwargs={'pk': self.pending.pk}),
                {'reason': 'Not authorized'},
            ),
            'link': (reverse('driver-link'), {'username': 'scope.unassigned'}),
        }

    def snapshot(self):
        return (
            PointTransaction.objects.count(),
            DriverStatusChange.objects.count(),
            list(
                DriverSponsorMembership.objects.order_by('pk').values_list(
                    'driver_id', 'sponsor_id', 'status'
                )
            ),
        )

    def test_non_sponsor_callers_are_refused_every_sponsor_action(self):
        callers = {
            'driver': self.approved.user,
            'pending driver': self.pending.user,
            'admin': self.admin_user,
            'staff with sponsor relation': self.staff_sponsor_user,
            'anonymous': None,
        }
        before = self.snapshot()

        for caller_name, user in callers.items():
            self.client.force_authenticate(user)
            for action_name, (url, data) in self.sponsor_requests().items():
                with self.subTest(caller=caller_name, action=action_name):
                    response = self.client.post(url, data, format='json')
                    self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        self.assertEqual(self.snapshot(), before)

    def test_signed_in_non_sponsors_get_the_sponsor_only_message(self):
        self.client.force_authenticate(self.approved.user)

        for action_name, (url, data) in self.sponsor_requests().items():
            with self.subTest(action=action_name):
                response = self.client.post(url, data, format='json')
                self.assertEqual(response.data['detail'], 'Only sponsor accounts can do this.')

    def test_sponsor_can_use_every_sponsor_action(self):
        self.client.force_authenticate(self.sponsor_user)
        expected = {
            'points': status.HTTP_201_CREATED,
            'approve': status.HTTP_200_OK,
            'link': status.HTTP_200_OK,
        }

        for action_name, (url, data) in self.sponsor_requests().items():
            if action_name == 'remove':
                continue  # Runs last below, since approve changes the same driver.
            with self.subTest(action=action_name):
                response = self.client.post(url, data, format='json')
                self.assertEqual(response.status_code, expected[action_name])

        url, data = self.sponsor_requests()['remove']
        self.assertEqual(self.client.post(url, data, format='json').status_code, status.HTTP_200_OK)

    def test_drivers_cannot_read_sponsor_driver_records(self):
        # Drivers read their own sponsors and balances through driver/sponsors/.
        self.client.force_authenticate(self.approved.user)

        list_response = self.client.get(reverse('driver-list'))
        detail_response = self.client.get(
            reverse('driver-detail', kwargs={'pk': self.approved.pk})
        )

        self.assertEqual(list_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(detail_response.status_code, status.HTTP_403_FORBIDDEN)


class PointHistoryApiTests(RoleScopedDriverTestData):
    def history(self, user, **params):
        self.client.force_authenticate(user)
        return self.client.get(reverse('point-history'), params)

    def test_drivers_see_only_their_own_history_with_reasons(self):
        response = self.history(self.approved.user)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([row['reason'] for row in response.data], ['Late log', 'Clean inspection'])
        self.assertEqual(response.data[0]['point_change'], -10)
        self.assertEqual(response.data[0]['changed_by_name'], 'Pat Sponsor')
        self.assertEqual(response.data[0]['sponsor_name'], 'Scope Freight')

    def test_sponsors_see_their_organizations_changes_and_can_filter_by_driver(self):
        everything = self.history(self.sponsor_user)
        self.assertEqual({row['driver_name'] for row in everything.data}, {'Avery Approved'})
        self.assertEqual(len(everything.data), 2)

        latest = self.history(self.sponsor_user, limit=1)
        self.assertEqual([row['reason'] for row in latest.data], ['Late log'])

        other_driver = self.history(self.sponsor_user, driver=self.outsider.pk)
        self.assertEqual(other_driver.data, [])
        self.assertEqual(self.history(self.sponsor_user, driver='abc').data, [])

    def test_admins_have_no_point_history(self):
        self.assertEqual(self.history(self.admin_user).status_code, status.HTTP_403_FORBIDDEN)


class PersonalDataAccessTests(RoleScopedDriverTestData):
    """Who can read a driver's record is decided by the backend, per request."""

    def detail_url(self, driver):
        return reverse('driver-detail', kwargs={'pk': driver.pk})

    def test_anonymous_requests_get_nothing(self):
        self.assertEqual(
            self.client.get(reverse('driver-list')).status_code, status.HTTP_403_FORBIDDEN
        )
        self.assertEqual(
            self.client.get(self.detail_url(self.approved)).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_a_driver_cannot_read_another_drivers_record(self):
        self.client.force_authenticate(self.approved.user)

        for driver in (self.approved, self.pending, self.outsider):
            with self.subTest(driver=driver.name):
                response = self.client.get(self.detail_url(driver))
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
                self.assertNotIn('username', response.data)

    def test_a_sponsor_only_reaches_their_own_companys_drivers(self):
        self.client.force_authenticate(self.sponsor_user)

        self.assertEqual(
            self.client.get(self.detail_url(self.approved)).status_code, status.HTTP_200_OK
        )
        self.assertEqual(
            self.client.get(self.detail_url(self.outsider)).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        points = self.client.post(
            reverse('driver-points', kwargs={'pk': self.outsider.pk}),
            {'point_change': 5, 'reason': 'Not my driver'},
            format='json',
        )
        self.assertEqual(points.status_code, status.HTTP_404_NOT_FOUND)

    def test_contact_details_are_shown_only_to_the_drivers_own_sponsors(self):
        self.approved.phone_number = '+18645550123'
        self.approved.save(update_fields=['phone_number'])
        self.approved.user.email = 'avery@example.com'
        self.approved.user.save(update_fields=['email'])
        self.client.force_authenticate(self.sponsor_user)

        row = self.client.get(self.detail_url(self.approved)).data
        listed = {
            driver['id']: driver for driver in self.client.get(reverse('driver-list')).data
        }[self.approved.pk]

        for record in (row, listed):
            self.assertEqual(record['phone_number'], '+18645550123')
            self.assertEqual(record['email'], 'avery@example.com')

        self.client.force_authenticate(self.other_sponsor_user)
        self.assertEqual(
            self.client.get(self.detail_url(self.approved)).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        listed = self.client.get(reverse('driver-list')).data
        self.assertNotIn('avery@example.com', str(listed))
        self.assertNotIn('+18645550123', str(listed))
        # Drivers never read each other's records.
        self.client.force_authenticate(self.pending.user)
        self.assertEqual(
            self.client.get(self.detail_url(self.approved)).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_personal_data_responses_are_never_cached(self):
        self.client.force_authenticate(self.sponsor_user)
        responses = [
            self.client.get(reverse('driver-list')),
            self.client.get(self.detail_url(self.approved)),
            self.client.get(reverse('point-history')),
            self.client.get(reverse('accounts:self-profile')),
        ]

        for response in responses:
            self.assertEqual(response.status_code, status.HTTP_200_OK)
            self.assertIn('no-store', response['Cache-Control'])

    def test_admin_directory_is_closed_to_drivers_and_sponsors(self):
        for user in (self.approved.user, self.sponsor_user):
            self.client.force_authenticate(user)
            self.assertEqual(
                self.client.get(reverse('accounts:admin-user-list')).status_code,
                status.HTTP_403_FORBIDDEN,
            )
            self.assertEqual(
                self.client.get(
                    reverse(
                        'accounts:admin-driver-detail', kwargs={'user_id': self.approved.user_id}
                    )
                ).status_code,
                status.HTTP_403_FORBIDDEN,
            )


class SponsorBehaviorApiTests(RoleScopedDriverTestData):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.braking = SponsorBehavior.objects.create(
            sponsor=cls.company, kind='bad', description='Hard braking', point_value=50
        )
        cls.inspection = SponsorBehavior.objects.create(
            sponsor=cls.company, kind='good', description='Clean inspection', point_value=100
        )
        cls.elsewhere = SponsorBehavior.objects.create(
            sponsor=cls.other_company, kind='good', description='On-time delivery', point_value=25
        )

    def list_as(self, user):
        self.client.force_authenticate(user)
        return self.client.get(reverse('point-behaviors'))

    def create_as(self, user, **data):
        self.client.force_authenticate(user)
        payload = {'kind': 'good', 'description': 'Zero idle time', 'point_value': 40, **data}
        return self.client.post(reverse('point-behaviors'), payload, format='json')

    def item_url(self, behavior):
        return reverse('point-behavior', args=[behavior.pk])

    def test_drivers_see_their_sponsors_behaviors_with_signed_points(self):
        response = self.list_as(self.approved.user)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [(row['kind'], row['description'], row['signed_points']) for row in response.data],
            [('bad', 'Hard braking', -50), ('good', 'Clean inspection', 100)],
        )

    def test_pending_drivers_also_see_the_list_and_unlinked_drivers_see_none(self):
        self.assertEqual(len(self.list_as(self.pending.user).data), 2)

        self.pending.memberships.all().delete()
        response = self.list_as(self.pending.user)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, [])

    def test_sponsor_creates_edits_and_deletes_their_behaviors(self):
        created = self.create_as(self.sponsor_user, description='  Zero   idle time ')
        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.data['description'], 'Zero idle time')
        behavior = SponsorBehavior.objects.get(pk=created.data['id'])
        self.assertEqual(behavior.sponsor, self.company)

        updated = self.client.patch(
            self.item_url(behavior), {'kind': 'bad', 'point_value': 15}, format='json'
        )
        self.assertEqual(updated.status_code, status.HTTP_200_OK)
        self.assertEqual(updated.data['signed_points'], -15)

        deleted = self.client.delete(self.item_url(behavior))
        self.assertEqual(deleted.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(SponsorBehavior.objects.filter(pk=behavior.pk).exists())

    def test_sponsors_cannot_see_or_change_another_organizations_behaviors(self):
        self.assertEqual(
            [row['description'] for row in self.list_as(self.other_sponsor_user).data],
            ['On-time delivery'],
        )
        self.client.force_authenticate(self.sponsor_user)
        url = self.item_url(self.elsewhere)
        self.assertEqual(self.client.patch(url, {'point_value': 1}, format='json').status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.elsewhere.refresh_from_db()
        self.assertEqual(self.elsewhere.point_value, 25)

    def test_drivers_and_admins_cannot_change_behaviors(self):
        self.assertEqual(self.create_as(self.approved.user).status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(self.approved.user)
        self.assertEqual(self.client.delete(self.item_url(self.braking)).status_code, 403)
        self.assertEqual(self.list_as(self.admin_user).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.create_as(self.admin_user).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(SponsorBehavior.objects.count(), 3)

    def test_invalid_behaviors_are_rejected(self):
        cases = {
            'blank description': ({'description': '   '}, 'description'),
            'control characters': ({'description': 'Bad\x00input'}, 'description'),
            'too long': ({'description': 'x' * 201}, 'description'),
            'zero points': ({'point_value': 0}, 'point_value'),
            'negative points': ({'point_value': -5}, 'point_value'),
            'too many points': ({'point_value': MAX_POINT_ADJUSTMENT + 1}, 'point_value'),
            'unknown kind': ({'kind': 'neutral'}, 'kind'),
            'duplicate': ({'kind': 'bad', 'description': 'hard BRAKING'}, 'description'),
        }
        for label, (data, field) in cases.items():
            with self.subTest(label):
                response = self.create_as(self.sponsor_user, **data)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(field, response.data)
        self.assertEqual(SponsorBehavior.objects.filter(sponsor=self.company).count(), 2)

    def test_each_kind_is_capped(self):
        SponsorBehavior.objects.bulk_create(
            SponsorBehavior(sponsor=self.company, kind='good', description=f'Award {n}', point_value=1)
            for n in range(SponsorBehavior.MAX_PER_KIND - 1)
        )
        response = self.create_as(self.sponsor_user)
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('kind', response.data)
        # The other kind still has room.
        self.assertEqual(self.create_as(self.sponsor_user, kind='bad').status_code, 201)


class SponsorDriverProfileTests(RoleScopedDriverTestData):
    """Sponsors keep a driver's name and phone current, plus their own org's details."""

    def url(self, driver):
        return reverse('driver-profile', kwargs={'pk': driver.pk})

    def test_sponsor_updates_name_phone_and_org_details(self):
        self.client.force_authenticate(self.sponsor_user)

        response = self.client.patch(
            self.url(self.approved),
            {
                'name': '  Avery   Q. Approved ',
                'phone_number': '(864) 555-0199',
                'employee_id': 'EMP-204',
                'vehicle': 'Truck 12',
                'hire_date': '2024-03-01',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['name'], 'Avery Q. Approved')
        self.assertEqual(response.data['phone_number'], '+18645550199')
        self.assertEqual(response.data['employee_id'], 'EMP-204')
        self.assertEqual(response.data['vehicle'], 'Truck 12')
        self.assertEqual(response.data['hire_date'], '2024-03-01')
        self.assertEqual(response.data['point_balance'], 40)
        membership = DriverSponsorMembership.objects.get(driver=self.approved, sponsor=self.company)
        self.assertEqual(membership.status, 'approved')
        self.assertEqual(membership.employee_id, 'EMP-204')

    def test_org_details_stay_with_the_organization_that_wrote_them(self):
        add_membership(self.approved, self.other_company)
        self.client.force_authenticate(self.sponsor_user)
        self.client.patch(
            self.url(self.approved), {'employee_id': 'SCOPE-1', 'vehicle': 'Rig A'}, format='json'
        )

        self.client.force_authenticate(self.other_sponsor_user)
        row = self.client.get(reverse('driver-detail', kwargs={'pk': self.approved.pk})).data

        self.assertEqual((row['employee_id'], row['vehicle'], row['hire_date']), ('', '', None))
        other = DriverSponsorMembership.objects.get(
            driver=self.approved, sponsor=self.other_company
        )
        self.assertEqual(other.employee_id, '')

    def test_a_partial_update_leaves_other_details_alone(self):
        self.approved.phone_number = '+18645550123'
        self.approved.save(update_fields=['phone_number'])
        self.client.force_authenticate(self.sponsor_user)

        response = self.client.patch(self.url(self.pending), {'vehicle': 'Van 3'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'pending')
        self.approved.refresh_from_db()
        self.assertEqual(self.approved.phone_number, '+18645550123')
        self.assertEqual(self.client.patch(self.url(self.pending), {}, format='json').status_code, 400)

    def test_invalid_details_are_rejected(self):
        self.client.force_authenticate(self.sponsor_user)
        for payload in (
            {'name': '   '},
            {'phone_number': '12'},
            {'employee_id': 'x' * 51},
            {'hire_date': '2999-01-01'},
            {'hire_date': 'not a date'},
        ):
            with self.subTest(payload=payload):
                response = self.client.patch(self.url(self.approved), payload, format='json')
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(next(iter(payload)), response.data)
        self.approved.refresh_from_db()
        self.assertEqual(self.approved.name, 'Avery Approved')

    def test_sponsors_cannot_edit_drivers_outside_their_organization(self):
        self.client.force_authenticate(self.sponsor_user)

        response = self.client.patch(self.url(self.outsider), {'name': 'Hijacked'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.outsider.refresh_from_db()
        self.assertEqual(self.outsider.name, 'Casey Outsider')

    def test_drivers_and_admins_cannot_use_the_sponsor_edit(self):
        for user in (self.approved.user, self.admin_user):
            with self.subTest(user=user.username):
                self.client.force_authenticate(user)
                response = self.client.patch(self.url(self.approved), {'name': 'X'}, format='json')
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.approved.refresh_from_db()
        self.assertEqual(self.approved.name, 'Avery Approved')

    def test_admin_viewing_as_the_sponsor_can_edit(self):
        self.client.force_login(self.admin_user)
        started = self.client.post(
            reverse('accounts:admin-impersonation-start', args=[self.sponsor_user.pk])
        )
        self.assertEqual(started.status_code, status.HTTP_200_OK)

        response = self.client.patch(
            self.url(self.approved), {'name': 'Renamed Driver'}, content_type='application/json'
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(
            AdminImpersonationEvent.objects.filter(
                admin=self.admin_user, target=self.sponsor_user, action='action'
            ).exists()
        )


class PointUndoTests(RoleScopedDriverTestData):
    """Sponsors undo their own adjustments; undone changes leave history and balances."""

    def entry(self, change):
        return PointTransaction.objects.get(
            driver=self.approved, sponsor=self.company, point_change=change
        )

    def undo(self, entry):
        return self.client.post(reverse('point-undo', kwargs={'pk': entry.pk}))

    def history(self):
        return self.client.get(reverse('point-history'), {'driver': self.approved.pk}).data

    def detail(self):
        return self.client.get(reverse('driver-detail', kwargs={'pk': self.approved.pk})).data

    def test_undoing_an_award_removes_it_from_history_and_the_balance(self):
        award = adjust_driver_points(
            driver=self.approved,
            changed_by_user=self.sponsor_user,
            point_change=25,
            reason='Entered by mistake',
        ).transaction
        self.client.force_authenticate(self.sponsor_user)

        response = self.undo(award)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, {'id': award.pk, 'balance': 40})
        self.assertEqual(self.detail()['point_balance'], 40)
        self.assertEqual([row['point_change'] for row in self.history()], [-10, 50])
        award.refresh_from_db()
        self.assertIsNotNone(award.undone_at)
        self.assertEqual(award.undone_by_user, self.sponsor_user)
        # The row is kept for auditing.
        self.assertTrue(PointTransaction.all_objects.filter(pk=award.pk).exists())

    def test_undoing_a_deduction_gives_the_points_back(self):
        self.client.force_authenticate(self.sponsor_user)

        response = self.undo(self.entry(-10))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['balance'], 50)
        self.assertEqual(self.detail()['point_balance'], 50)
        self.assertEqual([row['point_change'] for row in self.history()], [50])
        self.assertEqual(self.approved.point_balance_for(self.company.pk), 50)

    def test_the_driver_no_longer_sees_an_undone_change(self):
        self.client.force_authenticate(self.sponsor_user)
        self.undo(self.entry(-10))

        self.client.force_authenticate(self.approved.user)
        rows = self.client.get(reverse('point-history')).data

        self.assertEqual([row['point_change'] for row in rows], [50])
        self.assertTrue(all(row['can_undo'] is False for row in rows))
        sponsors = self.client.get(reverse('driver-sponsors')).data['memberships']
        self.assertEqual(sponsors[0]['point_balance'], 50)

    def test_an_award_already_spent_cannot_be_undone(self):
        adjust_driver_points(
            driver=self.approved,
            changed_by_user=self.sponsor_user,
            point_change=-35,
            reason='Spent most of it',
        )
        self.client.force_authenticate(self.sponsor_user)

        response = self.undo(self.entry(50))

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'insufficient_points')
        self.assertIsNone(self.entry(50).undone_at)
        self.assertEqual(self.approved.point_balance_for(self.company.pk), 5)

    def test_reward_purchases_cannot_be_undone(self):
        from .services.points import spend_driver_points

        purchase = spend_driver_points(
            driver=self.approved, sponsor_id=self.company.pk, point_cost=5, reason='Travel Mug'
        ).transaction
        self.client.force_authenticate(self.sponsor_user)

        rows = {row['id']: row['can_undo'] for row in self.history()}
        response = self.undo(purchase)

        self.assertFalse(rows[purchase.pk])
        self.assertTrue(rows[self.entry(50).pk])
        kinds = {row['id']: row['is_purchase'] for row in self.history()}
        self.assertEqual((kinds[purchase.pk], kinds[self.entry(-10).pk]), (True, False))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data['code'], 'not_an_adjustment')

    def test_an_undo_cannot_be_repeated(self):
        self.client.force_authenticate(self.sponsor_user)
        deduction = self.entry(-10)
        self.undo(deduction)

        response = self.undo(deduction)

        # Undone changes are invisible, so a second undo finds nothing.
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.approved.point_balance_for(self.company.pk), 50)

    def test_other_organizations_changes_look_missing(self):
        outsider_entry = PointTransaction.objects.get(driver=self.outsider)
        self.client.force_authenticate(self.sponsor_user)

        self.assertEqual(self.undo(outsider_entry).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(
            self.client.post(reverse('point-undo', kwargs={'pk': 999999})).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        outsider_entry.refresh_from_db()
        self.assertIsNone(outsider_entry.undone_at)

    def test_drivers_and_admins_cannot_undo_but_view_as_can(self):
        deduction = self.entry(-10)
        for user in (self.approved.user, self.admin_user):
            with self.subTest(user=user.username):
                self.client.force_authenticate(user)
                self.assertEqual(self.undo(deduction).status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(None)
        self.client.force_login(self.admin_user)
        self.client.post(
            reverse('accounts:admin-impersonation-start', args=[self.sponsor_user.pk])
        )
        self.assertEqual(self.undo(deduction).status_code, status.HTTP_200_OK)
        undone = PointTransaction.all_objects.get(pk=deduction.pk)
        self.assertIsNotNone(undone.undone_at)

    def test_a_driver_with_undone_history_is_still_protected_from_deletion(self):
        self.client.force_authenticate(self.sponsor_user)
        self.undo(self.entry(-10))
        self.undo(self.entry(50))
        self.assertFalse(PointTransaction.objects.filter(driver=self.approved).exists())

        with self.assertRaises(ProtectedError):
            self.approved.delete()


class DriverNoteTests(RoleScopedDriverTestData):
    """Internal notes are shared inside one sponsor organization and nowhere else."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.colleague = get_user_model().objects.create_user(
            username='scope.colleague', password='ExamplePassword123!', first_name='Robin'
        )
        SponsorAccount.objects.create(user=cls.colleague, company=cls.company)
        enroll_totp(cls.colleague)

    def url(self, driver=None):
        return reverse('driver-notes', kwargs={'pk': (driver or self.approved).pk})

    def note_url(self, note_id, driver=None):
        return reverse(
            'driver-delete-note', kwargs={'pk': (driver or self.approved).pk, 'note_id': note_id}
        )

    def write(self, body, user=None):
        self.client.force_authenticate(user or self.sponsor_user)
        return self.client.post(self.url(), {'body': body}, format='json')

    def test_colleagues_at_the_same_organization_share_notes(self):
        created = self.write('Prefers early routes.\r\n\r\n\r\n  Ask about   CDL renewal. ')

        self.assertEqual(created.status_code, status.HTTP_201_CREATED)
        self.assertEqual(created.data['body'], 'Prefers early routes.\n\nAsk about CDL renewal.')
        self.assertEqual(created.data['author_name'], 'Pat Sponsor')
        self.assertTrue(created.data['is_author'])

        self.client.force_authenticate(self.colleague)
        notes = self.client.get(self.url()).data
        self.assertEqual([note['id'] for note in notes], [created.data['id']])
        self.assertFalse(notes[0]['is_author'])

    def test_notes_are_newest_first_and_kept_per_driver(self):
        first = self.write('First').data
        second = self.write('Second').data
        self.client.post(self.url(self.pending), {'body': 'Pending note'}, format='json')

        notes = self.client.get(self.url()).data

        self.assertEqual([note['id'] for note in notes], [second['id'], first['id']])

    def test_other_organizations_and_drivers_never_see_notes(self):
        add_membership(self.approved, self.other_company)
        self.write('Internal only')

        self.client.force_authenticate(self.other_sponsor_user)
        self.assertEqual(self.client.get(self.url()).data, [])
        self.assertEqual(
            self.client.get(self.url(self.outsider)).status_code, status.HTTP_200_OK
        )
        for user in (self.approved.user, self.admin_user):
            with self.subTest(user=user.username):
                self.client.force_authenticate(user)
                self.assertEqual(self.client.get(self.url()).status_code, status.HTTP_403_FORBIDDEN)

    def test_drivers_outside_the_organization_are_404(self):
        self.client.force_authenticate(self.sponsor_user)
        self.assertEqual(self.client.get(self.url(self.outsider)).status_code, 404)
        self.assertEqual(
            self.client.post(self.url(self.outsider), {'body': 'x'}, format='json').status_code,
            404,
        )

    def test_blank_oversized_and_control_character_notes_are_rejected(self):
        for body in ('   \n  ', 'x' * 2001, 'bad\x00note'):
            with self.subTest(length=len(body)):
                response = self.write(body)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn('body', response.data)
        self.assertFalse(DriverNote.objects.exists())

    def test_only_the_author_can_delete_a_note(self):
        note = self.write('Keep this').data

        self.client.force_authenticate(self.colleague)
        self.assertEqual(self.client.delete(self.note_url(note['id'])).status_code, 403)
        self.client.force_authenticate(self.other_sponsor_user)
        self.assertEqual(self.client.delete(self.note_url(note['id'])).status_code, 404)
        self.client.force_authenticate(self.sponsor_user)
        self.assertEqual(
            self.client.delete(self.note_url(note['id'], driver=self.pending)).status_code, 404
        )

        self.assertEqual(self.client.delete(self.note_url(note['id'])).status_code, 204)
        self.assertFalse(DriverNote.objects.exists())

    def test_a_departed_authors_notes_remain(self):
        self.write('Written before leaving')
        self.sponsor_user.delete()

        self.client.force_authenticate(self.colleague)
        notes = self.client.get(self.url()).data

        self.assertEqual(notes[0]['author_name'], 'Former sponsor user')

    def test_admin_viewing_as_the_sponsor_can_write_notes_as_the_sponsor(self):
        self.write('Existing')
        self.client.force_authenticate(None)
        self.client.force_login(self.admin_user)
        self.client.post(
            reverse('accounts:admin-impersonation-start', args=[self.sponsor_user.pk])
        )

        self.assertEqual(len(self.client.get(self.url()).json()), 1)
        response = self.client.post(
            self.url(), {'body': 'From admin'}, content_type='application/json'
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(DriverNote.objects.count(), 2)
        self.assertTrue(
            AdminImpersonationEvent.objects.filter(
                admin=self.admin_user, target=self.sponsor_user, action='action'
            ).exists()
        )
