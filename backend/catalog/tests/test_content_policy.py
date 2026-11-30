from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import SimpleTestCase
from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import MFASettings, SponsorAccount, SponsorCompany
from catalog.content_policy import is_general_audience
from catalog.models import CatalogProduct

SAFE = {
    'id': 7,
    'title': 'Unisex Travel Backpack',
    'category': "men's clothing",
    'description': 'Fits a 15 inch laptop.',
    'image': 'https://fakestoreapi.com/img/bag.jpg',
    'price': 29.95,
}


class GeneralAudiencePolicyTests(SimpleTestCase):
    def test_family_friendly_products_pass(self):
        for category in ("men's clothing", "Women's Clothing", 'jewelery', 'electronics'):
            with self.subTest(category=category):
                self.assertTrue(is_general_audience({**SAFE, 'category': category}))

    def test_unknown_or_missing_categories_are_refused(self):
        for category in ('adult', 'weapons', '', None):
            with self.subTest(category=category):
                self.assertFalse(is_general_audience({**SAFE, 'category': category}))
        self.assertFalse(is_general_audience({k: v for k, v in SAFE.items() if k != 'category'}))
        self.assertFalse(is_general_audience(None))

    def test_blocked_terms_in_the_title_or_description_are_refused(self):
        for field, text in (
            ('title', 'Sexy Lace Lingerie Set'),
            ('title', 'Hunting Rifle Scope'),
            ('description', 'Pairs well with a glass of WINE.'),
            ('description', 'Holds two cigarettes and a lighter.'),
        ):
            with self.subTest(text=text):
                self.assertFalse(is_general_audience({**SAFE, field: text}))

    def test_terms_only_match_whole_words(self):
        # "Unisex" contains "sex", "Rumba" contains "rum", "begun" contains "gun".
        self.assertTrue(
            is_general_audience({**SAFE, 'title': 'Unisex Rumba Dance Shoes, sales begun'})
        )


class ProviderGeneralAudienceApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = SponsorCompany.objects.create(name='Policy Sponsor')
        cls.sponsor = get_user_model().objects.create_user(username='policy.sponsor')
        SponsorAccount.objects.create(user=cls.sponsor, company=cls.company)
        MFASettings.objects.create(user=cls.sponsor, totp_enabled=True)

    def setUp(self):
        self.client.force_authenticate(self.sponsor)

    @patch('catalog.fake_store.ProductProviderClient')
    def test_search_leaves_out_unsuitable_products(self, client_class):
        client_class.return_value.get_json.return_value = [
            SAFE,
            {**SAFE, 'id': 8, 'title': 'Travel Backpack for Beer Cans'},
            {**SAFE, 'id': 9, 'category': 'adult novelties'},
        ]

        response = self.client.get(reverse('catalog:sponsor-provider-search'), {'q': 'backpack'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual([row['external_product_id'] for row in response.data], ['7'])

    @patch('catalog.fake_store.ProductProviderClient')
    def test_browse_leaves_out_unsuitable_products(self, client_class):
        client_class.return_value.get_json.return_value = [
            SAFE,
            {**SAFE, 'id': 8, 'title': 'Travel Backpack for Beer Cans'},
            {**SAFE, 'id': 9, 'category': 'adult novelties'},
            {**SAFE, 'id': 10, 'title': 'Cotton Jacket'},
        ]

        response = self.client.get(reverse('catalog:sponsor-provider-search'))

        self.assertEqual(response.status_code, 200)
        self.assertEqual([row['external_product_id'] for row in response.data], ['7', '10'])

    @patch('catalog.fake_store.ProductProviderClient')
    def test_preview_and_import_refuse_unsuitable_products(self, client_class):
        client_class.return_value.get_json.return_value = {
            **SAFE,
            'description': 'Includes a pocket for your vape.',
        }

        preview = self.client.get(reverse('catalog:sponsor-provider-product', args=[7]))
        imported = self.client.post(
            reverse('catalog:sponsor-provider-import', args=[7]), {}, format='json'
        )

        for response in (preview, imported):
            self.assertEqual(response.status_code, 400)
            self.assertIn('general audience', response.data['detail'])
        self.assertFalse(CatalogProduct.objects.exists())

    @patch('catalog.fake_store.ProductProviderClient')
    def test_an_imported_product_that_becomes_unsuitable_is_taken_off_sale(self, client_class):
        client_class.return_value.get_json.return_value = SAFE
        product_id = self.client.post(
            reverse('catalog:sponsor-provider-import', args=[7]), {}, format='json'
        ).data['id']
        client_class.return_value.get_json.return_value = {**SAFE, 'title': 'Backpack Gun Holster'}

        response = self.client.post(
            reverse('catalog:sponsor-provider-refresh', args=[product_id]), {}, format='json'
        )

        self.assertEqual(response.status_code, 400)
        product = CatalogProduct.objects.get(pk=product_id)
        self.assertFalse(product.is_available)
        self.assertEqual(product.name, 'Unisex Travel Backpack')

    @patch('catalog.fake_store.ProductProviderClient')
    def test_the_scheduled_sync_counts_unsuitable_products_as_failed(self, client_class):
        product = CatalogProduct.objects.create(
            sponsor=self.company,
            name='Old Listing',
            price_usd='5.00',
            provider='fake_store',
            external_product_id='7',
        )
        client_class.return_value.get_json.return_value = {**SAFE, 'category': 'unknown'}
        output = StringIO()

        call_command('sync_catalog_products', stdout=output)

        self.assertIn('Refreshed 0 imported products; 1 failed.', output.getvalue())
        product.refresh_from_db()
        self.assertFalse(product.is_available)
