"""Order status, cancellation refunds, and the live provider price check."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone
from reports.invoices import InvoiceScope, build_invoice
from reports.models import CompletedSale
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Notification, SponsorAccount, SponsorCompany
from accounts.tests.common import enroll_totp
from catalog.models import CatalogProduct, Redemption
from catalog.providers import ProductProviderError
from drivers.models import PointTransaction
from drivers.services import can_undo
from drivers.testing import create_driver


class OrderFixtures(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.alpha = SponsorCompany.objects.create(name='Alpha Logistics', points_per_dollar=100)
        cls.beta = SponsorCompany.objects.create(name='Beta Transit', points_per_dollar=100)
        cls.sponsor = User.objects.create_user(username='alpha.sponsor')
        SponsorAccount.objects.create(user=cls.sponsor, company=cls.alpha)
        enroll_totp(cls.sponsor)
        cls.beta_sponsor = User.objects.create_user(username='beta.sponsor')
        SponsorAccount.objects.create(user=cls.beta_sponsor, company=cls.beta)
        enroll_totp(cls.beta_sponsor)
        cls.admin = User.objects.create_user(username='site.admin', is_staff=True)
        enroll_totp(cls.admin)
        cls.driver = create_driver(
            user=User.objects.create_user(username='dana.driver'),
            name='Dana Driver',
            sponsor=cls.alpha,
            status='approved',
        )
        cls.other = create_driver(
            user=User.objects.create_user(username='olly.driver'),
            name='Olly Driver',
            sponsor=cls.alpha,
            status='approved',
        )
        for driver in (cls.driver, cls.other):
            PointTransaction.objects.create(
                driver=driver,
                sponsor=cls.alpha,
                changed_by_user=cls.sponsor,
                point_change=5000,
                reason='Safe driving',
            )
        cls.mug = CatalogProduct.objects.create(
            sponsor=cls.alpha, name='Alpha Mug', price_usd='12.00'
        )

    def buy(self, driver=None, product=None):
        driver = driver or self.driver
        self.client.force_authenticate(driver.user)
        self.client.post(
            reverse('catalog:cart-items'), {'product_id': (product or self.mug).pk}, format='json'
        )
        review = self.client.post(reverse('catalog:cart-review'), {}, format='json')
        checkout = self.client.post(
            reverse('catalog:cart-checkout'),
            {'review_token': review.data['review_token']},
            format='json',
        )
        self.assertEqual(checkout.status_code, 200, checkout.data)
        return Redemption.objects.get(pk=checkout.data['purchase']['redemption_id'])

    def balance(self, driver=None):
        return (driver or self.driver).point_balance_for(self.alpha.pk)

    def sponsor_url(self, name, order, driver=None):
        return reverse(
            f'catalog:{name}',
            kwargs={'driver_id': (driver or self.driver).pk, 'pk': order.pk},
        )


class DriverCancellationTests(OrderFixtures):
    def test_new_orders_start_placed(self):
        order = self.buy()

        detail = self.client.get(reverse('catalog:purchase-detail', args=[order.pk]))

        self.assertEqual(detail.data['status'], 'placed')
        self.assertIsNone(detail.data['status_changed_at'])

    def test_cancelling_refunds_points_and_removes_the_sale(self):
        order = self.buy()
        self.assertEqual(self.balance(), 3800)

        response = self.client.post(reverse('catalog:purchase-cancel', args=[order.pk]))

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['purchase']['status'], 'cancelled')
        self.assertEqual(response.data['point_balance'], 5000)
        self.assertEqual(self.balance(), 5000)
        refund = PointTransaction.objects.filter(point_change=1200).get()
        self.assertEqual(refund.reason, f'Order #{order.pk} cancelled: points refunded')
        self.assertFalse(can_undo(refund))
        order.refresh_from_db()
        self.assertEqual(order.status_changed_by, self.driver.user)
        self.assertIsNotNone(order.sale.cancelled_at)

        self.client.force_authenticate(self.admin)
        report = self.client.get(reverse('reports:sales'), {'group_by': 'sponsor'})
        self.assertEqual(report.data['summary']['sale_count'], 0)
        invoice = build_invoice(InvoiceScope(self.alpha, None, None))
        self.assertEqual(invoice.sale_count, 0)

    def test_only_placed_orders_can_be_cancelled(self):
        order = self.buy()
        url = reverse('catalog:purchase-cancel', args=[order.pk])
        self.client.post(url)

        again = self.client.post(url)
        self.assertEqual(again.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(self.balance(), 5000)

        shipped = self.buy()
        Redemption.objects.filter(pk=shipped.pk).update(status=Redemption.SHIPPED)
        response = self.client.post(reverse('catalog:purchase-cancel', args=[shipped.pk]))
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIn('shipped', response.data['detail'])
        self.assertEqual(self.balance(), 3800)

    def test_cannot_cancel_another_drivers_order(self):
        order = self.buy(self.other)

        self.client.force_authenticate(self.driver.user)
        response = self.client.post(reverse('catalog:purchase-cancel', args=[order.pk]))

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(Redemption.objects.get(pk=order.pk).status, Redemption.PLACED)

    def test_a_cancelled_sale_stays_cancelled(self):
        order = self.buy()
        self.client.post(reverse('catalog:purchase-cancel', args=[order.pk]))
        sale = CompletedSale.objects.get(pk=order.sale_id)

        sale.cancelled_at = None
        with self.assertRaises(ValidationError):
            sale.save(update_fields=['cancelled_at'])


class SponsorOrderStatusTests(OrderFixtures):
    def test_sponsor_marks_shipped_then_delivered_and_the_driver_is_told(self):
        order = self.buy()
        self.client.force_authenticate(self.sponsor)
        url = self.sponsor_url('sponsor-purchase-status', order)

        with self.captureOnCommitCallbacks(execute=True):
            shipped = self.client.post(url, {'status': 'shipped'}, format='json')
        self.assertEqual(shipped.status_code, status.HTTP_200_OK, shipped.data)
        self.assertEqual(shipped.data['purchase']['status'], 'shipped')
        self.assertTrue(
            Notification.objects.filter(
                user=self.driver.user, message=f'Order #{order.pk} was marked shipped.'
            ).exists()
        )

        delivered = self.client.post(url, {'status': 'delivered'}, format='json')
        self.assertEqual(delivered.data['purchase']['status'], 'delivered')
        backwards = self.client.post(url, {'status': 'shipped'}, format='json')
        self.assertEqual(backwards.status_code, status.HTTP_409_CONFLICT)
        cancel = self.client.post(self.sponsor_url('sponsor-purchase-cancel', order))
        self.assertEqual(cancel.status_code, status.HTTP_409_CONFLICT)

        # Once shipped, the driver can no longer cancel.
        self.client.force_authenticate(self.driver.user)
        driver_cancel = self.client.post(reverse('catalog:purchase-cancel', args=[order.pk]))
        self.assertEqual(driver_cancel.status_code, status.HTTP_409_CONFLICT)

    def test_invalid_status_values(self):
        order = self.buy()
        self.client.force_authenticate(self.sponsor)
        url = self.sponsor_url('sponsor-purchase-status', order)

        for value in ('cancelled', 'placed', 'lost', None):
            with self.subTest(value=value):
                response = self.client.post(url, {'status': value}, format='json')
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_sponsor_cancel_refunds_and_notifies_the_driver(self):
        order = self.buy()
        self.client.force_authenticate(self.sponsor)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(self.sponsor_url('sponsor-purchase-cancel', order))

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(self.balance(), 5000)
        order.refresh_from_db()
        self.assertEqual(
            (order.status, order.status_changed_by), (Redemption.CANCELLED, self.sponsor)
        )
        self.assertTrue(
            Notification.objects.filter(
                user=self.driver.user, message__contains='cancelled by your sponsor'
            ).exists()
        )

    def test_another_organization_cannot_change_the_order(self):
        order = self.buy()
        self.client.force_authenticate(self.beta_sponsor)

        for name, body in (
            ('sponsor-purchase-status', {'status': 'shipped'}),
            ('sponsor-purchase-cancel', None),
        ):
            with self.subTest(name=name):
                response = self.client.post(self.sponsor_url(name, order), body, format='json')
                self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(Redemption.objects.get(pk=order.pk).status, Redemption.PLACED)

    def test_drivers_cannot_use_the_sponsor_endpoints(self):
        order = self.buy()

        response = self.client.post(
            self.sponsor_url('sponsor-purchase-status', order), {'status': 'shipped'}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


@patch('catalog.fake_store.ProductProviderClient')
class LivePriceCheckTests(OrderFixtures):
    sample = {
        'id': 7,
        'title': 'Travel Bag',
        'category': "men's clothing",
        'description': 'Travel essentials',
        'price': 30.00,
        'image': 'https://fakestoreapi.com/img/bag.jpg',
    }

    def setUp(self):
        self.bag = CatalogProduct.objects.create(
            sponsor=self.alpha,
            name='Travel Bag',
            description='Travel essentials',
            price_usd=Decimal('24.95'),
            provider='fake_store',
            external_product_id='7',
            last_synced_at=timezone.now() - timedelta(hours=3),
        )
        self.client.force_authenticate(self.driver.user)

    def add(self):
        return self.client.post(
            reverse('catalog:cart-items'), {'product_id': self.bag.pk}, format='json'
        )

    def test_adding_uses_the_live_price(self, provider):
        provider.return_value.get_json.return_value = self.sample

        response = self.add()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(
            response.data['live_check'], {'price_changed': ['Travel Bag'], 'provider_stale': False}
        )
        self.assertEqual(response.data['total_points'], 3000)
        provider.assert_called_with(timeout=2)

    def test_a_recent_sync_is_trusted(self, provider):
        CatalogProduct.objects.filter(pk=self.bag.pk).update(last_synced_at=timezone.now())

        response = self.add()

        self.assertEqual(response.data['live_check']['price_changed'], [])
        provider.return_value.get_json.assert_not_called()

    def test_provider_down_keeps_the_stored_price(self, provider):
        provider.return_value.get_json.side_effect = ProductProviderError('down')

        response = self.add()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['live_check'], {'price_changed': [], 'provider_stale': True})
        self.assertEqual(response.data['total_points'], 2495)

    def test_a_product_no_longer_suitable_cannot_be_added(self, provider):
        provider.return_value.get_json.return_value = {**self.sample, 'category': 'adult'}

        response = self.add()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.bag.refresh_from_db()
        self.assertFalse(self.bag.is_available)

    def test_review_refreshes_prices_before_signing(self, provider):
        provider.return_value.get_json.return_value = {**self.sample, 'price': 24.95}
        self.add()
        CatalogProduct.objects.filter(pk=self.bag.pk).update(
            last_synced_at=timezone.now() - timedelta(hours=3)
        )
        provider.return_value.get_json.return_value = self.sample

        review = self.client.post(reverse('catalog:cart-review'), {}, format='json')

        self.assertEqual(review.data['total_points'], 3000)
        self.assertEqual(review.data['live_check']['price_changed'], ['Travel Bag'])
        checkout = self.client.post(
            reverse('catalog:cart-checkout'),
            {'review_token': review.data['review_token']},
            format='json',
        )
        self.assertEqual(checkout.status_code, 200, checkout.data)
        self.assertEqual(checkout.data['purchase']['points_spent'], 3000)
