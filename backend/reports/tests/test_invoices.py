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


class InvoiceTestData(APITestCase):
    """Sales for two sponsors; Alpha's invoice is the one under test."""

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


class InvoiceApiTests(InvoiceTestData):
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
        self.assertEqual(rows[9][4], 'Item')
        self.assertEqual(
            rows[10][:8],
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
        self.assertEqual(rows[-2], ['Invoice total', '', '', '', '', '', '', '82.45'])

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


class InvoiceDriverFeeTests(InvoiceTestData):
    """Each driver's group shows the project's 1% fee on their purchases."""

    def test_each_driver_has_a_fee_from_their_sales(self):
        data = self.invoice()
        self.assertEqual(data['fee_rate_percent'], '1.00')
        fees = {group['driver']['name']: group['fee_usd'] for group in data['drivers']}
        # Alice: 1% of $64.95. Bob: 1% of $10.00 + $7.50 (the unitemized sale counts too).
        self.assertEqual(fees, {'Alice Driver': '0.6495', 'Bob Driver': '0.1750'})

    def test_fee_uses_the_share_recorded_on_each_sale(self):
        expected = sum(
            CompletedSale.objects.filter(sponsor=self.alpha, driver=self.alice).values_list(
                'project_share_usd', flat=True
            ),
            Decimal('0'),
        )
        self.assertEqual(Decimal(self.invoice()['drivers'][0]['fee_usd']), expected)

    def test_fee_follows_the_billing_period(self):
        data = self.invoice(start_date='2026-11-10')
        self.assertEqual(
            [(g['driver']['name'], g['fee_usd']) for g in data['drivers']],
            [('Alice Driver', '0.4495'), ('Bob Driver', '0.0750')],
        )

    def test_exports_show_each_drivers_fee(self):
        params = {'sponsor_id': self.alpha.pk}
        csv_response = self.client.get(self.export_url, {**params, 'file_format': 'csv'})
        rows = list(csv.reader(StringIO(csv_response.content.decode('utf-8-sig'))))
        self.assertIn(['Fee (1.00%): Alice Driver', '', '', '', '', '', '', '0.6495'], rows)
        self.assertIn(['Fee (1.00%): Bob Driver', '', '', '', '', '', '', '0.1750'], rows)

        html = self.client.get(self.export_url, {**params, 'file_format': 'html'})
        self.assertContains(html, 'Fee (1.00%)')
        self.assertContains(html, '$0.6495')

        pdf = self.client.get(self.export_url, {**params, 'file_format': 'pdf'})
        self.assertEqual(pdf.status_code, 200)


class InvoiceTotalFeeTests(InvoiceTestData):
    """The invoice summary: total sales, the fee rate, and the total fee due."""

    def test_total_fee_due_is_the_sum_of_driver_fees(self):
        data = self.invoice()
        driver_fees = sum((Decimal(group['fee_usd']) for group in data['drivers']), Decimal('0'))
        self.assertEqual(Decimal(data['total_fee_usd']), driver_fees)
        self.assertEqual(data['total_fee_usd'], '0.8245')
        self.assertEqual(data['total_usd'], '82.45')
        self.assertEqual(data['fee_rate_percent'], '1.00')

    def test_total_fee_due_matches_the_sales_report_project_share(self):
        report = self.client.get(
            reverse('reports:sales'), {'group_by': 'sponsor', 'sponsor_id': self.alpha.pk}
        )
        self.assertEqual(
            report.data['summary']['project_share_usd'], self.invoice()['total_fee_usd']
        )

    def test_total_fee_follows_the_period_and_is_zero_when_empty(self):
        self.assertEqual(self.invoice(start_date='2026-11-10')['total_fee_usd'], '0.5245')
        self.assertEqual(self.invoice(start_date='2027-01-01')['total_fee_usd'], '0.0000')

    def test_exports_show_the_summary_and_total_fee_due(self):
        params = {'sponsor_id': self.alpha.pk}
        response = self.client.get(self.export_url, {**params, 'file_format': 'csv'})
        rows = list(csv.reader(StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(
            rows[4:8],
            [
                ['Completed sales', '4'],
                ['Total sales (USD)', '82.45'],
                ['Fee rate', '1.00%'],
                ['Total fee due (USD)', '0.8245'],
            ],
        )
        self.assertEqual(rows[-1], ['Total fee due (1.00%)', '', '', '', '', '', '', '0.8245'])

        html = self.client.get(self.export_url, {**params, 'file_format': 'html'})
        self.assertContains(html, 'Invoice summary')
        self.assertContains(html, 'Total fee due (1.00%): $0.8245')

        pdf = self.client.get(self.export_url, {**params, 'file_format': 'pdf'})
        self.assertEqual(pdf.status_code, 200)


class AllSponsorInvoiceTests(InvoiceTestData):
    """sponsor_id=all: one invoice per sponsor with sales, plus combined totals."""

    def all_invoices(self, **params):
        response = self.client.get(self.url, {'sponsor_id': 'all', **params})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def test_one_invoice_per_sponsor_with_combined_totals(self):
        data = self.all_invoices()

        self.assertTrue(data['all_sponsors'])
        self.assertEqual(
            [invoice['sponsor']['name'] for invoice in data['invoices']],
            ['Alpha Logistics', 'Beta Transit'],
        )
        self.assertEqual(data['sale_count'], 5)
        self.assertEqual(data['total_usd'], '181.45')
        self.assertEqual(data['invoices'][0], self.invoice() | {'generated_at': ANY_TIME})

    def test_the_period_leaves_out_sponsors_without_sales(self):
        data = self.all_invoices(start_date='2026-11-10', end_date='2026-11-30')

        self.assertEqual(
            [invoice['sponsor']['name'] for invoice in data['invoices']], ['Alpha Logistics']
        )
        self.assertEqual(data['total_usd'], '52.45')

    def test_cancelled_sales_are_left_out(self):
        sale = CompletedSale.objects.get(reference='CORA-1')
        sale.cancelled_at = timezone.now()
        sale.save(update_fields=['cancelled_at'])

        data = self.all_invoices()

        self.assertEqual(
            [invoice['sponsor']['name'] for invoice in data['invoices']], ['Alpha Logistics']
        )

    def test_exports_have_a_section_per_sponsor(self):
        csv_response = self.client.get(self.export_url, {'sponsor_id': 'all', 'file_format': 'csv'})
        self.assertEqual(csv_response.status_code, 200)
        self.assertIn('invoice-all-sponsors', csv_response['Content-Disposition'])
        rows = list(csv.reader(StringIO(csv_response.content.decode('utf-8-sig'))))
        self.assertEqual(rows[0], ['Invoices', 'All sponsors'])
        self.assertIn(['Total sales (USD)', '181.45'], rows)
        self.assertIn(['Invoice', 'Alpha Logistics'], rows)
        self.assertIn(['Invoice', 'Beta Transit'], rows)

        html = self.client.get(self.export_url, {'sponsor_id': 'all', 'file_format': 'html'})
        page = b''.join(html.streaming_content if html.streaming else [html.content]).decode()
        self.assertIn('Invoices: all sponsors', page)
        self.assertIn('Invoice: Beta Transit', page)

        pdf = self.client.get(self.export_url, {'sponsor_id': 'all', 'file_format': 'pdf'})
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(b''.join(pdf.streaming_content).startswith(b'%PDF'))

    def test_an_empty_period_has_no_invoices(self):
        data = self.all_invoices(start_date='2020-01-01', end_date='2020-01-31')
        self.assertEqual((data['invoices'], data['total_usd']), ([], '0.00'))

        pdf = self.client.get(
            self.export_url,
            {
                'sponsor_id': 'all',
                'file_format': 'pdf',
                'start_date': '2020-01-01',
                'end_date': '2020-01-31',
            },
        )
        self.assertEqual(pdf.status_code, 200)


class _AnyTime:
    def __eq__(self, other):
        return isinstance(other, str)


ANY_TIME = _AnyTime()
