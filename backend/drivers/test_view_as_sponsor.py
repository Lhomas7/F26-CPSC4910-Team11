"""An administrator viewing as a sponsor can run that sponsor's program."""

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import AdminImpersonationEvent, SponsorAccount, SponsorCompany
from accounts.tests.common import enroll_totp
from catalog.models import CatalogProduct

from .models import DriverSponsorMembership
from .testing import create_driver, membership_status


class AdminViewingAsSponsorTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.company = SponsorCompany.objects.create(name='Lowcountry Freight')
        cls.sponsor = User.objects.create_user(username='va.sponsor')
        SponsorAccount.objects.create(user=cls.sponsor, company=cls.company)
        enroll_totp(cls.sponsor)
        cls.teammate = User.objects.create_user(username='va.teammate')
        SponsorAccount.objects.create(user=cls.teammate, company=cls.company)
        cls.driver = create_driver(
            user=User.objects.create_user(username='va.driver'),
            name='Viewed Driver',
            sponsor=cls.company,
        )
        cls.product = CatalogProduct.objects.create(
            sponsor=cls.company, name='Travel Mug', price_usd='10.00'
        )
        cls.admin = User.objects.create_user(username='va.admin', is_staff=True)
        enroll_totp(cls.admin)

    def setUp(self):
        self.client.force_login(self.admin)
        started = self.client.post(
            reverse('accounts:admin-impersonation-start', args=[self.sponsor.pk])
        )
        self.assertEqual(started.status_code, status.HTTP_200_OK, started.content)

    def audited(self):
        return list(
            AdminImpersonationEvent.objects.filter(
                admin=self.admin, target=self.sponsor, action='action'
            )
            .order_by('pk')
            .values_list('reason', flat=True)
        )

    def test_approve_award_and_edit_the_catalog(self):
        approve_url = reverse('driver-approve', args=[self.driver.pk])
        points_url = reverse('driver-points', args=[self.driver.pk])
        featured_url = reverse('catalog:sponsor-product-featured', args=[self.product.pk])

        approved = self.client.post(approve_url)
        awarded = self.client.post(
            points_url, {'point_change': 25, 'reason': 'Safe week'}, format='json'
        )
        featured = self.client.patch(featured_url, {'is_featured': True}, format='json')

        self.assertEqual(approved.status_code, status.HTTP_200_OK, approved.data)
        self.assertEqual(awarded.status_code, status.HTTP_201_CREATED, awarded.data)
        self.assertEqual(featured.status_code, status.HTTP_200_OK, featured.data)
        self.assertEqual(
            membership_status(self.driver, self.company), DriverSponsorMembership.APPROVED
        )
        self.assertEqual(self.driver.point_balance_for(self.company), 25)
        self.product.refresh_from_db()
        self.assertTrue(self.product.is_featured)
        self.assertEqual(
            self.audited(),
            [f'POST {approve_url}', f'POST {points_url}', f'PATCH {featured_url}'],
        )

    def test_team_membership_and_the_sponsors_own_account_stay_blocked(self):
        team = self.client.patch(
            reverse('accounts:sponsor-team-member', args=[self.teammate.pk]),
            {'is_active': False},
            format='json',
        )
        password = self.client.post(reverse('accounts:change-password'), {}, format='json')

        self.assertEqual(team.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(password.status_code, status.HTTP_403_FORBIDDEN)
        self.teammate.refresh_from_db()
        self.assertTrue(self.teammate.is_active)
        self.assertEqual(self.audited(), [])
