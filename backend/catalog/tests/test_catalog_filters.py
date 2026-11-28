from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import MFASettings, SponsorAccount, SponsorCompany
from catalog.models import CatalogProduct
from drivers.testing import create_driver


class CatalogFilterTestData(APITestCase):
    """One organization's catalog with in-stock and out-of-stock products."""

    url = reverse('catalog:browse')

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.company = SponsorCompany.objects.create(name='Filter Sponsor')
        cls.other_company = SponsorCompany.objects.create(name='Other Filter Sponsor')
        cls.sponsor = User.objects.create_user(username='filter.sponsor')
        SponsorAccount.objects.create(user=cls.sponsor, company=cls.company)
        MFASettings.objects.create(user=cls.sponsor, totp_enabled=True)
        cls.driver_user = User.objects.create_user(username='filter.driver')
        create_driver(user=cls.driver_user, name='Filter Driver', sponsor=cls.company, status='approved')
        for name, available in (
            ('Travel Mug', True),
            ('Insulated Mug', False),
            ('Safety Jacket', True),
        ):
            CatalogProduct.objects.create(
                sponsor=cls.company, name=name, price_usd='10.00', is_available=available
            )
        CatalogProduct.objects.create(sponsor=cls.other_company, name='Other Mug', price_usd='1.00')

    def setUp(self):
        self.client.force_authenticate(self.sponsor)

    def names(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200, response.data)
        return [product['name'] for product in response.data['results']], response.data['count']


class CatalogSearchTests(CatalogFilterTestData):
    def test_search_matches_part_of_the_name_ignoring_case(self):
        self.assertEqual(self.names(q='mUg'), (['Insulated Mug', 'Travel Mug'], 2))
        self.assertEqual(self.names(q='  safety   jacket '), (['Safety Jacket'], 1))

    def test_search_never_reaches_another_organizations_catalog(self):
        self.assertEqual(self.names(q='Other'), ([], 0))

    def test_blank_search_returns_everything(self):
        self.assertEqual(self.names(q='   ')[1], 3)

    def test_search_is_paged_after_filtering(self):
        response = self.client.get(self.url, {'q': 'mug', 'page_size': 1, 'page': 2})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 2)
        self.assertEqual([p['name'] for p in response.data['results']], ['Travel Mug'])

    def test_overlong_search_is_rejected(self):
        response = self.client.get(self.url, {'q': 'x' * 101})
        self.assertEqual(response.status_code, 400)
        self.assertIn('q', response.data)

    def test_a_driver_searches_only_their_active_sponsors_catalog(self):
        self.client.force_authenticate(self.driver_user)
        self.assertEqual(self.names(q='mug'), (['Insulated Mug', 'Travel Mug'], 2))
        self.assertEqual(self.names(q='Other'), ([], 0))

    def test_filters_cannot_choose_another_organization(self):
        response = self.client.get(self.url, {'q': 'mug', 'sponsor': self.other_company.pk})
        self.assertEqual(response.status_code, 400)
        self.assertIn('sponsor', response.data)


class CatalogAvailabilityFilterTests(CatalogFilterTestData):
    """Every catalog can show only in-stock or only out-of-stock products."""

    def test_each_availability_value(self):
        self.assertEqual(self.names(availability='available'), (['Safety Jacket', 'Travel Mug'], 2))
        self.assertEqual(self.names(availability='unavailable'), (['Insulated Mug'], 1))
        self.assertEqual(self.names(availability='')[1], 3)

    def test_availability_combines_with_search(self):
        self.assertEqual(self.names(q='mug', availability='available'), (['Travel Mug'], 1))
        self.assertEqual(self.names(q='jacket', availability='unavailable'), ([], 0))

    def test_an_unknown_availability_is_rejected(self):
        for value in ('yes', 'in_stock', 'true'):
            with self.subTest(value=value):
                response = self.client.get(self.url, {'availability': value})
                self.assertEqual(response.status_code, 400)
                self.assertIn('availability', response.data)

    def test_drivers_filter_only_their_sponsors_catalog(self):
        self.client.force_authenticate(self.driver_user)
        self.assertEqual(self.names(availability='unavailable'), (['Insulated Mug'], 1))
        self.assertEqual(self.names(availability='available')[1], 2)
