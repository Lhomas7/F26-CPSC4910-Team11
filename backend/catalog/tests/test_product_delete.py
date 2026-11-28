from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from reports.models import CompletedSale
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APITestCase

from accounts.models import MFASettings, SponsorAccount, SponsorCompany
from catalog.models import CartItem, CatalogProduct, Redemption, RedemptionItem
from catalog.services import delete_catalog_product
from drivers.testing import create_driver


class SponsorProductDeleteTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.company = SponsorCompany.objects.create(name='Delete Catalog Sponsor')
        cls.other_company = SponsorCompany.objects.create(name='Delete Other Sponsor')
        cls.sponsor = users.create_user(username='delete.sponsor')
        cls.colleague = users.create_user(username='delete.colleague')
        cls.outsider = users.create_user(username='delete.outsider')
        for user, company in (
            (cls.sponsor, cls.company),
            (cls.colleague, cls.company),
            (cls.outsider, cls.other_company),
        ):
            SponsorAccount.objects.create(user=user, company=company)
            MFASettings.objects.create(user=user, totp_enabled=True)
        cls.driver_user = users.create_user(username='delete.driver')
        cls.driver = create_driver(
            user=cls.driver_user, name='Delete Driver', sponsor=cls.company, status='approved'
        )

    def setUp(self):
        self.product = CatalogProduct.objects.create(
            sponsor=self.company, name='Travel Mug', price_usd=Decimal('12.50')
        )

    def url(self, product_id=None):
        return reverse(
            'catalog:sponsor-product-detail',
            kwargs={'product_id': self.product.pk if product_id is None else product_id},
        )

    def test_any_sponsor_in_the_organization_can_delete_a_product(self):
        self.client.force_authenticate(self.colleague)

        response = self.client.delete(self.url())

        self.assertEqual(response.status_code, 204)
        self.assertFalse(CatalogProduct.objects.filter(pk=self.product.pk).exists())
        self.client.force_authenticate(self.sponsor)
        catalog = self.client.get(reverse('catalog:browse')).json()
        self.assertEqual(catalog['count'], 0)

    def test_deleting_removes_it_from_carts_but_keeps_purchase_history(self):
        CartItem.objects.create(driver=self.driver, product=self.product)
        now = timezone.now()
        sale = CompletedSale.objects.create(
            driver=self.driver,
            sponsor=self.company,
            reference='delete-sale',
            gross_amount_usd=Decimal('12.50'),
            completed_at=now,
        )
        redemption = Redemption.objects.create(
            driver=self.driver, sponsor=self.company, sale=sale, total_points=1250, completed_at=now
        )
        item = RedemptionItem.objects.create(
            redemption=redemption,
            product=self.product,
            product_name='Travel Mug',
            unit_price_usd=Decimal('12.50'),
            unit_points=1250,
        )
        self.client.force_authenticate(self.sponsor)

        self.assertEqual(self.client.delete(self.url()).status_code, 204)

        self.assertFalse(CartItem.objects.filter(driver=self.driver).exists())
        item.refresh_from_db()
        self.assertIsNone(item.product_id)
        self.assertEqual((item.product_name, item.unit_points), ('Travel Mug', 1250))

    def test_another_organizations_product_and_missing_ids_both_return_404(self):
        self.client.force_authenticate(self.outsider)
        self.assertEqual(self.client.delete(self.url()).status_code, 404)
        self.assertEqual(self.client.delete(self.url(999999)).status_code, 404)
        self.assertTrue(CatalogProduct.objects.filter(pk=self.product.pk).exists())

    def test_drivers_admins_and_anonymous_users_cannot_delete(self):
        admin = get_user_model().objects.create_user(username='delete.admin', is_staff=True)
        MFASettings.objects.create(user=admin, totp_enabled=True)
        self.assertIn(self.client.delete(self.url()).status_code, {401, 403})
        for user in (self.driver_user, admin):
            with self.subTest(user=user.username):
                self.client.force_authenticate(user)
                self.assertEqual(self.client.delete(self.url()).status_code, 403)
        with self.assertRaises(PermissionDenied):
            delete_catalog_product(user=self.driver_user, product_id=self.product.pk)
        self.assertTrue(CatalogProduct.objects.filter(pk=self.product.pk).exists())

    def test_only_delete_is_supported_on_the_product_endpoint(self):
        self.client.force_authenticate(self.sponsor)
        self.assertEqual(self.client.get(self.url()).status_code, 405)
        self.assertEqual(self.client.patch(self.url(), {}, format='json').status_code, 405)
