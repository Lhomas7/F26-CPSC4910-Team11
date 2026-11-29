"""A sponsor user can view the site as one of their approved drivers and buy for them."""

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import AdminImpersonationEvent, SponsorAccount, SponsorCompany
from accounts.tests.common import enroll_totp
from catalog.models import CatalogProduct, Redemption

from .models import DriverSponsorMembership, PointTransaction
from .testing import add_membership, create_driver


class SponsorViewAsDriverTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.alpha = SponsorCompany.objects.create(name='Alpha Logistics', points_per_dollar=100)
        cls.beta = SponsorCompany.objects.create(name='Beta Transit', points_per_dollar=100)
        cls.sponsor = User.objects.create_user(username='alpha.sponsor', first_name='Ann')
        SponsorAccount.objects.create(user=cls.sponsor, company=cls.alpha)
        enroll_totp(cls.sponsor)
        cls.beta_sponsor = User.objects.create_user(username='beta.sponsor')
        SponsorAccount.objects.create(user=cls.beta_sponsor, company=cls.beta)
        enroll_totp(cls.beta_sponsor)
        # Driven for both organizations, so pinning to Alpha matters.
        cls.driver = create_driver(
            user=User.objects.create_user(username='shared.driver'),
            name='Shared Driver',
            sponsor=cls.alpha,
            status='approved',
        )
        add_membership(cls.driver, cls.beta)
        cls.applicant = create_driver(
            user=User.objects.create_user(username='applicant.driver'),
            name='Applicant Driver',
            sponsor=cls.alpha,
            status='pending',
        )
        cls.beta_only = create_driver(
            user=User.objects.create_user(username='beta.driver'),
            name='Beta Driver',
            sponsor=cls.beta,
            status='approved',
        )
        cls.mug = CatalogProduct.objects.create(
            sponsor=cls.alpha, name='Alpha Mug', price_usd='10.00'
        )
        cls.beta_mug = CatalogProduct.objects.create(
            sponsor=cls.beta, name='Beta Mug', price_usd='10.00'
        )
        for sponsor, actor in ((cls.alpha, cls.sponsor), (cls.beta, cls.beta_sponsor)):
            PointTransaction.objects.create(
                driver=cls.driver,
                sponsor=sponsor,
                changed_by_user=actor,
                point_change=5000,
                reason='Safe driving',
            )

    def start(self, driver=None):
        self.client.force_login(self.sponsor)
        return self.client.post(reverse('driver-view-as', args=[(driver or self.driver).pk]))

    def events(self, action):
        return AdminImpersonationEvent.objects.filter(
            admin=self.sponsor, target=self.driver.user, action=action
        )

    def test_start_switches_to_the_driver_and_is_audited(self):
        response = self.start()

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['impersonation']['impersonator_role'], 'sponsor')
        me = self.client.get(reverse('accounts:me')).data['user']
        self.assertEqual(me['username'], 'shared.driver')
        self.assertEqual(me['account_type'], 'driver')
        self.assertEqual(me['impersonation']['admin']['username'], 'alpha.sponsor')
        start = self.events('start').get()
        self.assertEqual(start.impersonator_role, 'sponsor')
        self.assertEqual(start.target_role, 'driver')

    def test_only_approved_drivers_in_the_sponsor_organization(self):
        pending = self.start(self.applicant)
        self.assertEqual(pending.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(pending.data['code'], 'view_as_not_your_driver')

        # Another organization's driver isn't even visible to this sponsor.
        foreign = self.start(self.beta_only)
        self.assertEqual(foreign.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(AdminImpersonationEvent.objects.exists())

    def test_drivers_and_admins_cannot_use_the_sponsor_endpoint(self):
        self.client.force_login(self.driver.user)
        url = reverse('driver-view-as', args=[self.driver.pk])
        self.assertEqual(self.client.post(url).status_code, status.HTTP_403_FORBIDDEN)

    def test_sponsor_cannot_use_the_admin_endpoint(self):
        self.client.force_login(self.sponsor)
        response = self.client.post(
            reverse('accounts:admin-impersonation-start', args=[self.driver.user.pk])
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_catalog_and_points_are_pinned_to_the_sponsor(self):
        self.start()

        switch = self.client.post(
            reverse('driver-sponsors-active'), {'sponsor_id': self.beta.pk}, format='json'
        )
        self.assertEqual(switch.status_code, status.HTTP_403_FORBIDDEN)
        catalog = self.client.get(reverse('catalog:browse'))
        names = {product['name'] for product in catalog.data['results']}
        self.assertEqual(names, {'Alpha Mug'})
        apply = self.client.post(
            reverse('driver-sponsors-apply'), {'sponsor_ids': [self.beta.pk]}, format='json'
        )
        self.assertEqual(apply.status_code, status.HTTP_403_FORBIDDEN)

    def test_checkout_while_viewing_spends_the_driver_points_with_this_sponsor(self):
        self.start()

        added = self.client.post(
            reverse('catalog:cart-items'), {'product_id': self.mug.pk}, format='json'
        )
        self.assertIn(added.status_code, (200, 201), added.data)
        review = self.client.post(reverse('catalog:cart-review'), {}, format='json')
        self.assertEqual(review.status_code, 200, review.data)
        with self.captureOnCommitCallbacks(execute=True):
            checkout = self.client.post(
                reverse('catalog:cart-checkout'),
                {'review_token': review.data['review_token']},
                format='json',
            )

        self.assertEqual(checkout.status_code, 200, checkout.data)
        self.assertEqual(self.driver.point_balance_for(self.alpha.pk), 4000)
        self.assertEqual(self.driver.point_balance_for(self.beta.pk), 5000)
        self.assertEqual(Redemption.objects.get().sponsor, self.alpha)
        actions = list(self.events('action').values_list('reason', 'impersonator_role'))
        self.assertIn(('POST /api/cart/checkout/', 'sponsor'), actions)

    def test_account_and_security_writes_are_blocked(self):
        self.start()

        response = self.client.post(
            reverse('accounts:change-password'),
            {'current_password': 'x', 'password': 'y', 'password_confirm': 'y'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_stop_returns_to_the_sponsor(self):
        self.start()

        response = self.client.post(reverse('accounts:view-as-stop'))

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['username'], 'alpha.sponsor')
        me = self.client.get(reverse('accounts:me')).data['user']
        self.assertEqual(me['account_type'], 'sponsor')
        self.assertNotIn('impersonation', me)
        self.assertEqual(self.events('stop').get().impersonator_role, 'sponsor')

    def test_dropping_the_driver_ends_the_session_but_not_the_sponsor_sign_in(self):
        self.start()
        DriverSponsorMembership.objects.filter(driver=self.driver, sponsor=self.alpha).update(
            status=DriverSponsorMembership.DROPPED
        )

        response = self.client.get(reverse('catalog:browse'))

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIn('sponsor account', response.json()['detail'])
        invalidated = self.events('invalidate').get()
        self.assertEqual(invalidated.reason, 'view_as_not_your_driver')
        stopped = self.client.post(reverse('accounts:view-as-stop'))
        self.assertEqual(stopped.data['username'], 'alpha.sponsor')

    def test_a_second_session_cannot_start_while_one_is_active(self):
        self.start()

        # The request now runs as the driver, who cannot use the sponsor endpoint.
        response = self.client.post(reverse('driver-view-as', args=[self.driver.pk]))

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.events('start').count(), 1)
