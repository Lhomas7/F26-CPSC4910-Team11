from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import MFASettings, SponsorAccount, SponsorCompany
from catalog.models import CatalogProduct
from drivers.testing import create_driver


class FeaturedProductTests(APITestCase):
    """Sponsors highlight products; drivers see them through the browse API."""

    browse_url = reverse('catalog:browse')

    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.company = SponsorCompany.objects.create(name='Featured Sponsor')
        cls.other_company = SponsorCompany.objects.create(name='Other Featured Sponsor')
        cls.sponsor = User.objects.create_user(username='featured.sponsor')
        SponsorAccount.objects.create(user=cls.sponsor, company=cls.company)
        MFASettings.objects.create(user=cls.sponsor, totp_enabled=True)
        cls.driver_user = User.objects.create_user(username='featured.driver')
        create_driver(
            user=cls.driver_user, name='Featured Driver', sponsor=cls.company, status='approved'
        )
        cls.mug = CatalogProduct.objects.create(
            sponsor=cls.company, name='Travel Mug', price_usd='10.00'
        )
        cls.jacket = CatalogProduct.objects.create(
            sponsor=cls.company, name='Safety Jacket', price_usd='40.00'
        )
        cls.other = CatalogProduct.objects.create(
            sponsor=cls.other_company, name='Other Mug', price_usd='1.00'
        )

    def setUp(self):
        self.client.force_authenticate(self.sponsor)

    def feature(self, product, value=True):
        return self.client.patch(
            reverse('catalog:sponsor-product-featured', args=[product.pk]),
            {'is_featured': value},
            format='json',
        )

    def browse_names(self, **params):
        response = self.client.get(self.browse_url, params)
        self.assertEqual(response.status_code, 200, response.data)
        return [product['name'] for product in response.data['results']]

    def test_sponsor_features_and_unfeatures_a_product(self):
        response = self.feature(self.mug)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['is_featured'])
        self.mug.refresh_from_db()
        self.assertTrue(self.mug.is_featured)

        self.assertFalse(self.feature(self.mug, False).data['is_featured'])
        self.mug.refresh_from_db()
        self.assertFalse(self.mug.is_featured)

    def test_driver_can_list_only_featured_products(self):
        self.feature(self.jacket)
        self.client.force_authenticate(self.driver_user)

        self.assertEqual(self.browse_names(featured='true'), ['Safety Jacket'])
        results = self.client.get(self.browse_url).data['results']
        self.assertEqual(
            {p['name']: p['is_featured'] for p in results},
            {'Safety Jacket': True, 'Travel Mug': False},
        )

    def test_invalid_featured_filter_is_rejected(self):
        response = self.client.get(self.browse_url, {'featured': 'yes'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('featured', response.data)

    def test_requires_a_json_boolean(self):
        for value in ('true', 1, None):
            with self.subTest(value=value):
                self.assertEqual(self.feature(self.mug, value).status_code, 400)

    def test_cannot_feature_another_organizations_product(self):
        self.assertEqual(self.feature(self.other).status_code, 404)
        self.other.refresh_from_db()
        self.assertFalse(self.other.is_featured)

    def test_drivers_cannot_feature_products(self):
        self.client.force_authenticate(self.driver_user)
        self.assertEqual(self.feature(self.mug).status_code, 403)

    def test_featured_section_is_capped(self):
        limit = CatalogProduct.MAX_FEATURED_PER_SPONSOR
        CatalogProduct.objects.bulk_create(
            CatalogProduct(
                sponsor=self.company, name=f'Item {i}', price_usd='1.00', is_featured=True
            )
            for i in range(limit)
        )

        response = self.feature(self.mug)

        self.assertEqual(response.status_code, 400)
        self.assertIn('is_featured', response.data)
        # Unfeaturing is always allowed, even at the cap.
        featured = CatalogProduct.objects.filter(sponsor=self.company, is_featured=True).first()
        self.assertEqual(self.feature(featured, False).status_code, 200)
