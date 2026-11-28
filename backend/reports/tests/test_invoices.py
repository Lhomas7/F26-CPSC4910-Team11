import csv
from datetime import datetime
from decimal import Decimal
from io import StringIO

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import SponsorCompany
from accounts.tests.common import enroll_totp
from catalog.models import CatalogProduct, Redemption, RedemptionItem
from drivers.testing import create_driver
from reports.models import CompletedSale


def at(month, day):
    return datetime(2026, month, day, 14, 0, tzinfo=timezone.get_current_timezone())


class InvoiceApiTests(APITestCase):
    url = reverse('reports:invoice')
    export_url = reverse('reports:invoice-export')

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username='invoice.admin', password='x')
        enroll_totp(cls.admin)
        cls.alpha = SponsorCompany.objects.create(name='Alpha Logistics')
        cls.beta = SponsorCompany.objects.create(name='Beta Transit')
        cls.bob = create_driver(
            user=User.objects.create_user(username='bob.invoice'),
            name='Bob Driver',
            sponsor=cls.alpha,
            status='approved',
        )
        cls.alice = create_driver(
            user=User.objects.create_user(username='alice.invoice'),
            name='Alice Driver',
            sponsor=cls.alpha,
            status='approved',
        )
        cls.cora = create_driver(
            user=User.objects.create_user(username='cora.invoice'),
            name='Cora Driver',
            sponsor=cls.beta,
            status='approved',
        )
        cls.mug = CatalogProduct.objects.create(
            sponsor=cls.alpha, name='Travel Mug', price_usd='10.00'
        )
        cls.sale(cls.alice, cls.alpha, 'ALICE-1', at(11, 3), [('Travel Mug', '10.00', 2)])
        cls.sale(
            cls.alice,
            cls.alpha,
            'ALICE-2',
            at(11, 18),
            [('Safety Jacket', '40.00', 1), ('Road Atlas', '4.95', 1)],
        )
        cls.sale(cls.bob, cls.alpha, 'BOB-1', at(10, 30), [('Travel Mug', '10.00', 1)])
        cls.sale(cls.cora, cls.beta, 'CORA-1', at(11, 5), [('Beta Hat', '99.00', 1)])
        # A sale recorded without item snapshots, like local demo data.
        CompletedSale.objects.create(
            sponsor=cls.alpha,
            driver=cls.bob,
            reference='BOB-DEMO',
            gross_amount_usd=Decimal('7.50'),
            completed_at=at(11, 20),
        )

    @classmethod
    def sale(cls, driver, sponsor, reference, completed_at, items):
        gross = sum((Decimal(price) * quantity for _, price, quantity in items), Decimal('0'))
        sale = CompletedSale.objects.create(
            sponsor=sponsor,
            driver=driver,
            reference=reference,
            gross_amount_usd=gross,
            completed_at=completed_at,
        )
        redemption = Redemption.objects.create(
            driver=driver, sponsor=sponsor, sale=sale, total_points=1, completed_at=completed_at
        )
        for name, price, quantity in items:
            RedemptionItem.objects.create(
                redemption=redemption,
                product_name=name,
                unit_price_usd=Decimal(price),
                unit_points=100,
                quantity=quantity,
            )

    def setUp(self):
        self.client.force_authenticate(self.admin)

    def invoice(self, **params):
        response = self.client.get(self.url, {'sponsor_id': self.alpha.pk, **params})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def test_items_and_prices_are_grouped_by_driver(self):
        data = self.invoice()

        self.assertEqual(data['sponsor'], {'id': self.alpha.pk, 'name': 'Alpha Logistics'})
        self.assertEqual(
            [group['driver']['name'] for group in data['drivers']], ['Alice Driver', 'Bob Driver']
        )
        alice = data['drivers'][0]
        self.assertEqual(
            [
                (
                    i['reference'],
                    i['product_name'],
                    i['unit_price_usd'],
                    i['quantity'],
                    i['line_total_usd'],
                )
                for i in alice['items']
            ],
            [
                ('ALICE-1', 'Travel Mug', '10.00', 2, '20.00'),
                ('ALICE-2', 'Safety Jacket', '40.00', 1, '40.00'),
                ('ALICE-2', 'Road Atlas', '4.95', 1, '4.95'),
            ],
        )
        self.assertEqual(alice['sale_count'], 2)
        self.assertEqual(alice['subtotal_usd'], '64.95')
        self.assertEqual(data['total_usd'], '82.45')
        self.assertEqual(data['sale_count'], 4)

    def test_unitemized_sales_still_appear_at_their_recorded_amount(self):
        bob = self.invoice()['drivers'][1]
        self.assertEqual(bob['items'][-1]['product_name'], 'Purchase (items not itemized)')
        self.assertEqual(bob['items'][-1]['line_total_usd'], '7.50')
        self.assertEqual(bob['subtotal_usd'], '17.50')

    def test_prices_are_the_checkout_snapshot_not_the_current_catalog(self):
        CatalogProduct.objects.filter(pk=self.mug.pk).update(price_usd='99.00')
        alice = self.invoice()['drivers'][0]
        self.assertEqual(alice['items'][0]['unit_price_usd'], '10.00')

    def test_date_range_limits_the_invoice(self):
        data = self.invoice(start_date='2026-11-01', end_date='2026-11-18')
        self.assertEqual([group['driver']['name'] for group in data['drivers']], ['Alice Driver'])
        self.assertEqual(data['total_usd'], '64.95')
        self.assertEqual((data['start_date'], data['end_date']), ('2026-11-01', '2026-11-18'))

    def test_an_empty_period_has_no_drivers_and_a_zero_total(self):
        data = self.invoice(start_date='2027-01-01')
        self.assertEqual(data['drivers'], [])
        self.assertEqual(data['total_usd'], '0.00')

    def test_requires_a_valid_sponsor_and_dates(self):
        for params in (
            {},
            {'sponsor_id': 999999},
            {'sponsor_id': 'x'},
            {'sponsor_id': self.alpha.pk, 'start_date': 'soon'},
            {'sponsor_id': self.alpha.pk, 'start_date': '2026-11-20', 'end_date': '2026-11-01'},
            {'sponsor_id': self.alpha.pk, 'driver_id': self.alice.pk},
        ):
            with self.subTest(params=params):
                self.assertEqual(self.client.get(self.url, params).status_code, 400)

    def test_only_mfa_enrolled_administrators(self):
        unenrolled = User.objects.create_user(username='invoice.unenrolled', is_staff=True)
        for user in (self.alice.user, unenrolled):
            with self.subTest(user=user.username):
                self.client.force_authenticate(user)
                response = self.client.get(self.url, {'sponsor_id': self.alpha.pk})
                self.assertEqual(response.status_code, 403)
                export = self.client.get(
                    self.export_url, {'sponsor_id': self.alpha.pk, 'file_format': 'csv'}
                )
                self.assertEqual(export.status_code, 403)

    def test_csv_export_matches_the_invoice(self):
        response = self.client.get(
            self.export_url, {'sponsor_id': self.alpha.pk, 'file_format': 'csv'}
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertIn(f'invoice-sponsor-{self.alpha.pk}-', response['Content-Disposition'])
        rows = list(csv.reader(StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(rows[0], ['Invoice', 'Alpha Logistics'])
        self.assertEqual(rows[4][4], 'Item')
        self.assertEqual(
            rows[5][:8],
            [
                'Alice Driver',
                'alice.invoice',
                'ALICE-1',
                '2026-11-03 14:00',
                'Travel Mug',
                '10.00',
                '2',
                '20.00',
            ],
        )
        self.assertIn(['Subtotal: Alice Driver', '', '', '', '', '', '', '64.95'], rows)
        self.assertEqual(rows[-1], ['Invoice total', '', '', '', '', '', '', '82.45'])

    def test_html_and_pdf_exports(self):
        SponsorCompany.objects.filter(pk=self.alpha.pk).update(name='<b>Alpha</b> & Co')
        html = self.client.get(
            self.export_url, {'sponsor_id': self.alpha.pk, 'file_format': 'html'}
        )
        self.assertContains(html, '&lt;b&gt;Alpha&lt;/b&gt; &amp; Co')
        self.assertContains(html, 'Safety Jacket')
        self.assertContains(html, 'Invoice total: $82.45')
        self.assertNotContains(html, 'Beta Hat')

        pdf = self.client.get(self.export_url, {'sponsor_id': self.alpha.pk, 'file_format': 'pdf'})
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(b''.join(pdf.streaming_content).startswith(b'%PDF-'))
        empty = self.client.get(
            self.export_url,
            {'sponsor_id': self.alpha.pk, 'start_date': '2027-01-01', 'file_format': 'pdf'},
        )
        self.assertEqual(empty.status_code, 200)
        bad = self.client.get(self.export_url, {'sponsor_id': self.alpha.pk, 'file_format': 'xlsx'})
        self.assertEqual(bad.status_code, 400)
