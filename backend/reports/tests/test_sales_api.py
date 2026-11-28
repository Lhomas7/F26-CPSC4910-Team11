import csv
import re
from datetime import datetime
from decimal import Decimal
from io import BytesIO, StringIO
from unittest.mock import patch
from xml.etree import ElementTree
from zipfile import ZipFile

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import SponsorAccount, SponsorCompany
from accounts.tests.common import enroll_totp
from drivers.models import DriverSponsorMembership
from drivers.testing import add_membership, create_driver
from reports.models import CompletedSale


class SalesReportApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username='report.admin',
            password='ExamplePassword123!',
        )
        enroll_totp(cls.admin)
        cls.alpha = SponsorCompany.objects.create(name='Alpha Logistics')
        cls.beta = SponsorCompany.objects.create(name='Beta Transit')
        cls.driver_a = create_driver(
            user=User.objects.create_user(username='alice.driver'),
            name='Alice Driver',
            sponsor=cls.alpha,
            status='approved',
        )
        cls.driver_b = create_driver(
            user=User.objects.create_user(username='bob.driver'),
            name='Bob Driver',
            sponsor=cls.alpha,
            status='approved',
        )
        cls.driver_c = create_driver(
            user=User.objects.create_user(username='cora.driver'),
            name='Cora Driver',
            sponsor=cls.beta,
            status='approved',
        )
        for reference, driver, sponsor, amount in (
            ('A-1', cls.driver_a, cls.alpha, '10.00'),
            ('A-2', cls.driver_a, cls.alpha, '24.95'),
            ('B-1', cls.driver_b, cls.alpha, '5.05'),
            ('C-1', cls.driver_c, cls.beta, '100.00'),
        ):
            CompletedSale.objects.create(
                sponsor=sponsor,
                driver=driver,
                reference=reference,
                gross_amount_usd=Decimal(amount),
                completed_at=timezone.now(),
            )

    def authenticate_admin(self):
        self.client.force_authenticate(self.admin)

    def test_csv_export_includes_all_grouped_rows_in_applied_scope_and_totals(self):
        self.authenticate_admin()
        scope = {'group_by': 'driver', 'sponsor_id': self.alpha.pk}
        first_page = self.client.get(reverse('reports:sales'), {**scope, 'page_size': 1})
        self.assertEqual(len(first_page.data['results']), 1)
        response = self.client.get(reverse('reports:sales-export'), {**scope, 'file_format': 'csv'})

        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response['Cache-Control'])
        self.assertIn(f'sales-by-driver-sponsor-{self.alpha.pk}-', response['Content-Disposition'])
        rows = list(csv.reader(StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(
            rows[0],
            [
                'Sponsor',
                'Driver',
                'Username',
                'Completed sales',
                'Gross sales (USD)',
                'Project share (USD)',
                'Report name',
                'Sponsor filter',
                'Driver filter',
                'Generated (UTC)',
                'Date range',
            ],
        )
        self.assertEqual([row[1] for row in rows[1:-1]], ['Alice Driver', 'Bob Driver'])
        summary = first_page.data['summary']
        self.assertEqual(
            rows[-1][:6],
            [
                'Total',
                '',
                '',
                str(summary['sale_count']),
                summary['gross_sales_usd'],
                summary['project_share_usd'],
            ],
        )
        self.assertEqual(rows[-1][6:9], ['Sales by Driver', f'ID {self.alpha.pk}', 'All drivers'])
        generated = datetime.fromisoformat(rows[-1][9])
        self.assertEqual(rows[-1][10], 'All dates')
        self.assertEqual(generated.utcoffset().total_seconds(), 0)
        self.assertEqual(rows[1][6:], rows[-1][6:])

    def test_both_csv_encodings_export_the_same_data(self):
        self.authenticate_admin()
        SponsorCompany.objects.filter(pk=self.alpha.pk).update(name='Café Logistics')
        url = reverse('reports:sales-export')
        scope = {'group_by': 'sponsor', 'sponsor_id': self.alpha.pk}
        with patch('reports.exports.datetime') as clock:
            clock.now.return_value = timezone.now()
            excel = self.client.get(url, {**scope, 'file_format': 'csv'})
            plain = self.client.get(url, {**scope, 'file_format': 'csv-utf8'})

        self.assertTrue(excel.content.startswith(b'\xef\xbb\xbf'))
        self.assertEqual(excel.content[3:], plain.content)
        self.assertIn('Café Logistics', plain.content.decode('utf-8'))
        self.assertIn('-utf8.csv', plain['Content-Disposition'])

    def test_all_export_formats_match_filtered_and_empty_report_totals(self):
        self.authenticate_admin()
        empty = SponsorCompany.objects.create(name='Empty export scope')
        url = reverse('reports:sales-export')
        ns = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
        for sponsor in (self.alpha, empty):
            with self.subTest(sponsor=sponsor.pk):
                scope = {'group_by': 'sponsor', 'sponsor_id': sponsor.pk}
                displayed = self.client.get(reverse('reports:sales'), scope).data
                summary = displayed['summary']
                expected = (
                    str(summary['sale_count']),
                    summary['gross_sales_usd'],
                    summary['project_share_usd'],
                )

                csv_file = self.client.get(url, {**scope, 'file_format': 'csv'})
                rows = list(csv.reader(StringIO(csv_file.content.decode('utf-8-sig'))))
                self.assertEqual(len(rows), displayed['count'] + 2)
                self.assertEqual(tuple(rows[-1][1:4]), expected)

                xlsx = self.client.get(url, {**scope, 'file_format': 'xlsx'})
                with ZipFile(BytesIO(b''.join(xlsx.streaming_content))) as workbook:
                    sheet = ElementTree.fromstring(workbook.read('xl/worksheets/sheet1.xml'))
                total_row = 7 + displayed['count']
                for column, value in zip('BCD', expected, strict=True):
                    cell = sheet.findtext(f".//s:c[@r='{column}{total_row}']/s:v", namespaces=ns)
                    self.assertEqual(Decimal(cell), Decimal(value))

                html = self.client.get(url, {**scope, 'file_format': 'html'})
                html_totals = html.content.decode().split('<tfoot>', 1)[1].split('</tfoot>', 1)[0]
                for value in expected:
                    self.assertIn(f'<td class="number">{value}</td>', html_totals)

                # Read the last three values emitted by the real PDF table without adding a test dependency.
                with patch('reportlab.rl_config.pageCompression', 0):
                    pdf = self.client.get(url, {**scope, 'file_format': 'pdf'})
                pdf_bytes = b''.join(pdf.streaming_content)
                self.assertEqual(
                    re.findall(rb'\(([0-9.]+)\) Tj', pdf_bytes)[-3:],
                    [value.encode() for value in expected],
                )

    def test_exports_keep_formula_like_names_as_text_and_xlsx_money_numeric(self):
        self.authenticate_admin()
        SponsorCompany.objects.filter(pk=self.alpha.pk).update(name='  =1+1, "Example"')
        url = reverse('reports:sales-export')
        scope = {'group_by': 'sponsor', 'sponsor_id': self.alpha.pk}
        csv_response = self.client.get(url, {**scope, 'file_format': 'csv'})
        rows = list(csv.reader(StringIO(csv_response.content.decode('utf-8-sig'))))
        self.assertEqual(rows[1][0], '\'  =1+1, "Example"')

        response = self.client.get(url, {**scope, 'file_format': 'xlsx'})
        self.assertEqual(response.status_code, 200)
        self.assertIn('.xlsx', response['Content-Disposition'])
        ns = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
        with ZipFile(BytesIO(b''.join(response.streaming_content))) as workbook:
            cells = ElementTree.fromstring(workbook.read('xl/worksheets/sheet1.xml'))
            strings = ElementTree.fromstring(workbook.read('xl/sharedStrings.xml'))
        name = cells.find(".//s:c[@r='A7']", ns)
        gross = cells.find(".//s:c[@r='C7']", ns)
        share = cells.find(".//s:c[@r='D8']", ns)
        self.assertEqual(name.get('t'), 's')
        self.assertEqual(
            strings[int(name.findtext('s:v', namespaces=ns))][0].text, '  =1+1, "Example"'
        )
        self.assertIsNone(cells.find('.//s:f', ns))
        self.assertEqual(gross.get('t', 'n'), 'n')
        self.assertEqual(Decimal(gross.findtext('s:v', namespaces=ns)), Decimal('40.00'))
        self.assertEqual(Decimal(share.findtext('s:v', namespaces=ns)), Decimal('0.4000'))

    def test_export_enforces_admin_mfa_and_valid_scope(self):
        url = reverse('reports:sales-export')
        query = {'group_by': 'sponsor', 'file_format': 'csv'}
        self.client.force_authenticate(self.driver_a.user)
        self.assertEqual(self.client.get(url, query).status_code, 403)
        unenrolled = User.objects.create_user(username='unenrolled.export', is_staff=True)
        self.client.force_authenticate(unenrolled)
        self.assertEqual(self.client.get(url, query).status_code, 403)
        self.authenticate_admin()
        self.assertEqual(self.client.get(url, {**query, 'file_format': 'unknown'}).status_code, 400)
        self.assertEqual(
            self.client.get(url, {**query, 'driver_id': self.driver_a.pk}).status_code, 400
        )

    def test_html_export_escapes_names_and_keeps_the_applied_totals(self):
        self.authenticate_admin()
        SponsorCompany.objects.filter(pk=self.alpha.pk).update(name='<img src=x> & Logistics')
        response = self.client.get(
            reverse('reports:sales-export'),
            {
                'group_by': 'sponsor',
                'sponsor_id': self.alpha.pk,
                'file_format': 'html',
            },
        )
        self.assertContains(response, '&lt;img src=x&gt; &amp; Logistics')
        self.assertNotContains(response, '<img src=x>')
        self.assertNotContains(response, 'Beta Transit')
        self.assertContains(response, '<td class="number">40.00</td>')
        self.assertContains(response, '<td class="number">0.4000</td>')
        self.assertIn('.html', response['Content-Disposition'])
        self.assertIn('no-store', response['Cache-Control'])

    def test_print_exports_handle_empty_results(self):
        self.authenticate_admin()
        empty = SponsorCompany.objects.create(name='No sales yet')
        url = reverse('reports:sales-export')
        scope = {'group_by': 'sponsor', 'sponsor_id': empty.pk}
        html = self.client.get(url, {**scope, 'file_format': 'html'})
        self.assertContains(html, 'No completed sales match this report.')
        self.assertContains(html, '<td class="number">0.0000</td>')

        pdf = self.client.get(url, {**scope, 'file_format': 'pdf'})
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertIn('.pdf', pdf['Content-Disposition'])
        self.assertIn('no-store', pdf['Cache-Control'])
        self.assertTrue(b''.join(pdf.streaming_content).startswith(b'%PDF-'))

    def test_reports_require_enrolled_administrator(self):
        driver_response = self.client.get(
            reverse('reports:sales'),
            {'group_by': 'sponsor'},
        )
        sponsor_user = User.objects.create_user(username='report.sponsor')
        SponsorAccount.objects.create(user=sponsor_user, company=self.alpha)
        self.client.force_authenticate(sponsor_user)
        sponsor_response = self.client.get(
            reverse('reports:sales'),
            {'group_by': 'sponsor'},
        )
        self.assertEqual(driver_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(sponsor_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_sales_by_sponsor_supports_all_or_one_sponsor(self):
        self.authenticate_admin()
        all_response = self.client.get(
            reverse('reports:sales'),
            {'group_by': 'sponsor'},
        )
        one_response = self.client.get(
            reverse('reports:sales'),
            {'group_by': 'sponsor', 'sponsor_id': self.alpha.pk},
        )
        self.assertEqual(all_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [row['sponsor']['name'] for row in all_response.data['results']],
            [
                'Alpha Logistics',
                'Beta Transit',
            ],
        )
        self.assertEqual(
            all_response.data['summary'],
            {
                'sale_count': 4,
                'gross_sales_usd': '140.00',
                'project_share_usd': '1.4000',
                'project_share_rate_percent': '1.00',
            },
        )
        self.assertEqual(one_response.data['count'], 1)
        self.assertEqual(one_response.data['summary']['gross_sales_usd'], '40.00')

    def test_sales_by_driver_supports_organization_and_driver_scope(self):
        self.authenticate_admin()
        sponsor_response = self.client.get(
            reverse('reports:sales'),
            {'group_by': 'driver', 'sponsor_id': self.alpha.pk},
        )
        driver_response = self.client.get(
            reverse('reports:sales'),
            {
                'group_by': 'driver',
                'sponsor_id': self.alpha.pk,
                'driver_id': self.driver_a.pk,
            },
        )
        self.assertEqual(
            [row['driver']['username'] for row in sponsor_response.data['results']],
            ['alice.driver', 'bob.driver'],
        )
        self.assertEqual(driver_response.data['summary']['sale_count'], 2)
        self.assertEqual(driver_response.data['summary']['project_share_usd'], '0.3495')

    def test_driver_scope_requires_matching_sponsor_and_driver_group(self):
        self.authenticate_admin()
        missing_driver = self.client.get(
            reverse('reports:sales'),
            {'group_by': 'driver', 'driver_id': 999999},
        )
        wrong_sponsor = self.client.get(
            reverse('reports:sales'),
            {
                'group_by': 'driver',
                'sponsor_id': self.beta.pk,
                'driver_id': self.driver_a.pk,
            },
        )
        sponsor_group = self.client.get(
            reverse('reports:sales'),
            {
                'group_by': 'sponsor',
                'sponsor_id': self.alpha.pk,
                'driver_id': self.driver_a.pk,
            },
        )
        for response in (missing_driver, wrong_sponsor, sponsor_group):
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_one_driver_can_be_reported_without_choosing_a_sponsor(self):
        DriverSponsorMembership.objects.filter(driver=self.driver_a).update(status='dropped')
        add_membership(self.driver_a, self.beta)
        CompletedSale.objects.create(
            sponsor=self.beta,
            driver=self.driver_a,
            reference='ALICE-BETA',
            gross_amount_usd=Decimal('50.00'),
            completed_at=timezone.now(),
        )
        self.authenticate_admin()
        scope = {'group_by': 'driver', 'driver_id': self.driver_a.pk}

        summary = self.client.get(reverse('reports:sales'), scope)
        detail = self.client.get(reverse('reports:sales'), {**scope, 'view': 'detail'})

        self.assertEqual(summary.status_code, 200, summary.data)
        # One row for each sponsor the Driver bought from, and nobody else's sales.
        self.assertEqual(
            [(row['sponsor']['name'], row['sale_count']) for row in summary.data['results']],
            [('Alpha Logistics', 2), ('Beta Transit', 1)],
        )
        self.assertEqual(summary.data['summary']['gross_sales_usd'], '84.95')
        self.assertEqual(
            sorted(row['reference'] for row in detail.data['results']),
            ['A-1', 'A-2', 'ALICE-BETA'],
        )
        self.assertTrue(
            all(row['driver']['id'] == self.driver_a.pk for row in detail.data['results'])
        )

        export = self.client.get(
            reverse('reports:sales-export'), {**scope, 'view': 'detail', 'file_format': 'csv'}
        )
        rows = list(csv.reader(StringIO(export.content.decode('utf-8-sig'))))
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[1][-4:-2], ['All sponsors', f'ID {self.driver_a.pk}'])

    def test_options_list_every_driver_until_a_sponsor_is_chosen(self):
        self.authenticate_admin()
        response = self.client.get(reverse('reports:sales-options'))
        self.assertEqual(
            [item['username'] for item in response.data['drivers']],
            ['alice.driver', 'bob.driver', 'cora.driver'],
        )

    def test_options_return_all_sponsors_and_only_selected_sponsor_drivers(self):
        self.authenticate_admin()
        response = self.client.get(
            reverse('reports:sales-options'),
            {'sponsor_id': self.alpha.pk},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item['name'] for item in response.data['sponsors']],
            [
                'Alpha Logistics',
                'Beta Transit',
            ],
        )
        self.assertEqual(
            [item['username'] for item in response.data['drivers']],
            [
                'alice.driver',
                'bob.driver',
            ],
        )

    def test_empty_scope_returns_zero_totals_and_no_rows(self):
        empty = SponsorCompany.objects.create(name='Empty Sponsor')
        self.authenticate_admin()
        response = self.client.get(
            reverse('reports:sales'),
            {'group_by': 'sponsor', 'sponsor_id': empty.pk},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['results'], [])
        self.assertEqual(response.data['summary']['gross_sales_usd'], '0.00')
        self.assertEqual(response.data['summary']['project_share_usd'], '0.0000')

    def test_transferred_driver_remains_selectable_for_historical_sponsor(self):
        DriverSponsorMembership.objects.filter(driver=self.driver_a).update(status='dropped')
        add_membership(self.driver_a, self.beta)
        self.authenticate_admin()
        options = self.client.get(reverse('reports:sales-options'), {'sponsor_id': self.alpha.pk})
        self.assertIn(self.driver_a.pk, [row['id'] for row in options.data['drivers']])
        response = self.client.get(
            reverse('reports:sales'),
            {
                'group_by': 'driver',
                'sponsor_id': self.alpha.pk,
                'driver_id': self.driver_a.pk,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['summary']['gross_sales_usd'], '34.95')

    def test_rejects_unknown_or_malformed_query_parameters(self):
        self.authenticate_admin()
        responses = (
            self.client.get(reverse('reports:sales'), {'group_by': 'company'}),
            self.client.get(reverse('reports:sales'), {'group_by': 'sponsor', 'sponsor_id': 'x'}),
            self.client.get(reverse('reports:sales'), {'group_by': 'sponsor', 'extra': 'x'}),
            self.client.get(reverse('reports:sales-options'), {'extra': 'x'}),
        )
        for response in responses:
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_both_endpoints_require_admin_mfa_enrollment(self):
        unenrolled = User.objects.create_user(username='unenrolled.admin', is_staff=True)
        self.client.force_authenticate(unenrolled)
        for endpoint in ('sales', 'sales-options'):
            with self.subTest(endpoint=endpoint):
                response = self.client.get(
                    reverse(f'reports:{endpoint}'),
                    {'group_by': 'sponsor'} if endpoint == 'sales' else {},
                )
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_pagination_preserves_whole_scope_totals(self):
        self.authenticate_admin()
        first = self.client.get(
            reverse('reports:sales'),
            {
                'group_by': 'driver',
                'page_size': 1,
            },
        )
        second = self.client.get(
            reverse('reports:sales'),
            {
                'group_by': 'driver',
                'page_size': 1,
                'page': 2,
            },
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.data['count'], 3)
        self.assertEqual(len(first.data['results']), 1)
        self.assertNotEqual(first.data['results'], second.data['results'])
        self.assertEqual(first.data['summary'], second.data['summary'])
        self.assertEqual(first.data['summary']['gross_sales_usd'], '140.00')
        self.assertEqual(first.data['summary']['project_share_usd'], '1.4000')
        invalid = self.client.get(
            reverse('reports:sales'),
            {
                'group_by': 'driver',
                'page_size': 1,
                'page': 999,
            },
        )
        self.assertEqual(invalid.status_code, 404)

    def test_one_driver_is_grouped_separately_for_each_sale_sponsor(self):
        DriverSponsorMembership.objects.filter(driver=self.driver_a).update(status='dropped')
        add_membership(self.driver_a, self.beta)
        CompletedSale.objects.create(
            sponsor=self.beta,
            driver=self.driver_a,
            reference='TRANSFER-SALE',
            gross_amount_usd=Decimal('0.01'),
            completed_at=timezone.now(),
        )
        self.authenticate_admin()
        response = self.client.get(reverse('reports:sales'), {'group_by': 'driver'})
        rows = [row for row in response.data['results'] if row['driver']['id'] == self.driver_a.pk]
        self.assertEqual(len(rows), 2)
        self.assertEqual({row['sponsor']['id'] for row in rows}, {self.alpha.pk, self.beta.pk})
        self.assertEqual({row['project_share_usd'] for row in rows}, {'0.3495', '0.0001'})
        options = self.client.get(reverse('reports:sales-options'), {'sponsor_id': self.alpha.pk})
        self.assertEqual([row['id'] for row in options.data['drivers']].count(self.driver_a.pk), 1)


class SalesReportDetailAndDateTests(APITestCase):
    """Sales by sponsor: summary or one row per sale, inside an optional date range."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username='detail.admin', password='x')
        enroll_totp(cls.admin)
        cls.alpha = SponsorCompany.objects.create(name='Alpha Logistics')
        cls.beta = SponsorCompany.objects.create(name='Beta Transit')
        cls.alice = create_driver(
            user=User.objects.create_user(username='alice.detail'),
            name='Alice Driver',
            sponsor=cls.alpha,
            status='approved',
        )
        cls.cora = create_driver(
            user=User.objects.create_user(username='cora.detail'),
            name='Cora Driver',
            sponsor=cls.beta,
            status='approved',
        )
        for reference, driver, sponsor, amount, day in (
            ('OCT-A', cls.alice, cls.alpha, '10.00', 5),
            ('NOV-A', cls.alice, cls.alpha, '20.00', 10),
            ('NOV-C', cls.cora, cls.beta, '100.00', 20),
        ):
            completed = datetime(
                2026,
                10 if reference.startswith('OCT') else 11,
                day,
                15,
                30,
                tzinfo=timezone.get_current_timezone(),
            )
            CompletedSale.objects.create(
                sponsor=sponsor,
                driver=driver,
                reference=reference,
                gross_amount_usd=Decimal(amount),
                completed_at=completed,
            )

    def setUp(self):
        self.client.force_authenticate(self.admin)

    def report(self, **params):
        response = self.client.get(reverse('reports:sales'), {'group_by': 'sponsor', **params})
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def test_summary_is_the_default_view(self):
        data = self.report()
        self.assertEqual(data['scope']['view'], 'summary')
        self.assertEqual(
            [(row['sponsor']['name'], row['sale_count']) for row in data['results']],
            [('Alpha Logistics', 2), ('Beta Transit', 1)],
        )

    def test_detail_lists_each_sale_with_its_driver_and_fee(self):
        data = self.report(view='detail')

        self.assertEqual(data['count'], 3)
        self.assertEqual([row['reference'] for row in data['results']], ['OCT-A', 'NOV-A', 'NOV-C'])
        first = data['results'][0]
        self.assertEqual(first['gross_sales_usd'], '10.00')
        self.assertEqual(first['project_share_usd'], '0.1000')
        self.assertEqual(first['driver']['name'], 'Alice Driver')
        self.assertEqual(first['sponsor']['name'], 'Alpha Logistics')
        self.assertTrue(first['completed_at'].startswith('2026-10-05T15:30'))
        self.assertEqual(data['summary']['gross_sales_usd'], '130.00')

    def test_date_range_is_inclusive_and_filters_summary_and_detail(self):
        for view in ('summary', 'detail'):
            with self.subTest(view=view):
                data = self.report(view=view, start_date='2026-11-10', end_date='2026-11-20')
                self.assertEqual(data['summary']['sale_count'], 2)
                self.assertEqual(data['summary']['gross_sales_usd'], '120.00')
                self.assertEqual(data['scope']['start_date'], '2026-11-10')
                self.assertEqual(data['scope']['end_date'], '2026-11-20')
        self.assertEqual(self.report(start_date='2026-11-11')['summary']['sale_count'], 1)
        self.assertEqual(self.report(end_date='2026-10-31')['summary']['sale_count'], 1)
        one_sponsor = self.report(view='detail', sponsor_id=self.alpha.pk, start_date='2026-11-01')
        self.assertEqual([row['reference'] for row in one_sponsor['results']], ['NOV-A'])

    def test_rejects_bad_views_and_dates(self):
        url = reverse('reports:sales')
        for params in (
            {'view': 'everything'},
            {'start_date': '11/10/2026'},
            {'end_date': 'soon'},
            {'start_date': '2026-11-20', 'end_date': '2026-11-10'},
        ):
            with self.subTest(params=params):
                response = self.client.get(url, {'group_by': 'sponsor', **params})
                self.assertEqual(response.status_code, 400)

    def test_detail_exports_list_each_sale_and_the_date_range(self):
        url = reverse('reports:sales-export')
        scope = {
            'group_by': 'sponsor',
            'view': 'detail',
            'start_date': '2026-11-01',
            'end_date': '2026-11-30',
        }
        response = self.client.get(url, {**scope, 'file_format': 'csv'})
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'sales-by-sponsor-detail-from-2026-11-01-to-2026-11-30-',
            response['Content-Disposition'],
        )
        rows = list(csv.reader(StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(
            rows[0][:7],
            [
                'Completed (UTC)',
                'Reference',
                'Sponsor',
                'Driver',
                'Username',
                'Gross sales (USD)',
                'Project share (USD)',
            ],
        )
        self.assertEqual([row[1] for row in rows[1:-1]], ['NOV-A', 'NOV-C'])
        self.assertEqual(rows[1][0], '2026-11-10 15:30')
        self.assertEqual(rows[-1][:7], ['Total (2 sales)', '', '', '', '', '120.00', '1.2000'])
        self.assertEqual(rows[-1][7], 'Sales by Sponsor (detail)')
        self.assertEqual(rows[-1][-1], '2026-11-01 to 2026-11-30')

        html = self.client.get(url, {**scope, 'file_format': 'html'})
        self.assertContains(html, 'NOV-C')
        self.assertNotContains(html, 'OCT-A')
        self.assertContains(html, '2026-11-01 to 2026-11-30')
        self.assertContains(html, '<td class="number">120.00</td>')

        for file_format in ('xlsx', 'pdf', 'csv-utf8'):
            with self.subTest(file_format=file_format):
                export = self.client.get(url, {**scope, 'file_format': file_format})
                self.assertEqual(export.status_code, 200)

        summary_pdf = self.client.get(
            url, {'group_by': 'sponsor', 'start_date': '2026-11-01', 'file_format': 'pdf'}
        )
        self.assertEqual(summary_pdf.status_code, 200)
