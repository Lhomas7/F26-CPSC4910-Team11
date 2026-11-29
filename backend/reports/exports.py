import csv
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO

from django.http import FileResponse, HttpResponse
from xlsxwriter import Workbook

from .services import (
    GROUP_DRIVER,
    VIEW_DETAIL,
    SalesReportScope,
    sales_report_detail_queryset,
    sales_report_queryset,
)

CSV_TYPE = 'text/csv; charset=utf-8'
XLSX_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
# How each trailing numeric column is formatted: a count, dollars to the cent,
# or the project share to four places.
SUMMARY_KINDS = ('count', 'usd2', 'usd4')
DETAIL_KINDS = ('usd2', 'usd4')
XLSX_FORMATS = {'count': '#,##0', 'usd2': '"$"#,##0.00', 'usd4': '"$"#,##0.0000'}


@dataclass(frozen=True)
class SalesExport:
    scope: SalesReportScope
    generated_at: datetime
    headings: tuple[str, ...]
    rows: list[tuple]
    total: tuple
    numeric_kinds: tuple[str, ...] = SUMMARY_KINDS

    @property
    def title(self):
        title = f'Sales by {self.scope.group_by.title()}'
        return f'{title} (detail)' if self.scope.view == VIEW_DETAIL else title

    @property
    def label_count(self):
        return len(self.headings) - len(self.numeric_kinds)

    @property
    def date_range(self):
        start, end = self.scope.start_date, self.scope.end_date
        if not start and not end:
            return 'All dates'
        if start and end:
            return f'{start.isoformat()} to {end.isoformat()}'
        return f'From {start.isoformat()}' if start else f'Through {end.isoformat()}'

    def filename(self, extension):
        name = f'sales-by-{self.scope.group_by}'
        if self.scope.view == VIEW_DETAIL:
            name += '-detail'
        if self.scope.sponsor_id:
            name += f'-sponsor-{self.scope.sponsor_id}'
        if self.scope.driver_id:
            name += f'-driver-{self.scope.driver_id}'
        if self.scope.start_date:
            name += f'-from-{self.scope.start_date.isoformat()}'
        if self.scope.end_date:
            name += f'-to-{self.scope.end_date.isoformat()}'
        return f'{name}-{self.generated_at:%Y-%m-%d}.{extension}'


def build_sales_export(scope):
    if scope.view == VIEW_DETAIL:
        return _build_detail_export(scope)
    by_driver = scope.group_by == GROUP_DRIVER
    labels = ('Sponsor', 'Driver', 'Username') if by_driver else ('Sponsor',)
    headings = (*labels, 'Completed sales', 'Gross sales (USD)', 'Project share (USD)')
    rows = []
    count, gross, share = 0, Decimal('0.00'), Decimal('0.0000')
    for row in sales_report_queryset(scope).iterator():
        names = (row['sponsor__name'],)
        if by_driver:
            names += (row['driver__name'], row['driver__user__username'])
        row_count = row['sale_count']
        row_gross = row['gross_sales_usd'].quantize(Decimal('0.01'))
        row_share = row['project_share_usd'].quantize(Decimal('0.0001'))
        rows.append((*names, row_count, row_gross, row_share))
        # Sum the actual exported rows so concurrent sales cannot split totals from detail.
        count += row_count
        gross += row_gross
        share += row_share
    total = ('Total', *('' for _ in labels[1:]), count, gross, share)
    return SalesExport(scope, datetime.now(UTC), headings, rows, total)


def _build_detail_export(scope):
    """One row per sale, totalled from the rows actually exported."""
    headings = (
        'Completed (UTC)',
        'Reference',
        'Sponsor',
        'Driver',
        'Username',
        'Gross sales (USD)',
        'Project share (USD)',
    )
    rows = []
    gross, share = Decimal('0.00'), Decimal('0.0000')
    for row in sales_report_detail_queryset(scope).iterator():
        row_gross = row['gross_amount_usd'].quantize(Decimal('0.01'))
        row_share = row['project_share_usd'].quantize(Decimal('0.0001'))
        rows.append(
            (
                row['completed_at'].astimezone(UTC).strftime('%Y-%m-%d %H:%M'),
                row['reference'],
                row['sponsor__name'],
                row['driver__name'],
                row['driver__user__username'],
                row_gross,
                row_share,
            )
        )
        gross += row_gross
        share += row_share
    count = len(rows)
    total = (f'Total ({count:,} {"sale" if count == 1 else "sales"})', '', '', '', '', gross, share)
    return SalesExport(scope, datetime.now(UTC), headings, rows, total, DETAIL_KINDS)


def _safe_csv_cell(value):
    if isinstance(value, str) and (
        value.startswith(('\t', '\r', '\n'))
        or value.lstrip().startswith(('=', '+', '-', '@', '＝', '＋', '－', '＠'))
    ):
        return "'" + value
    return value


def sales_csv_response(report, *, excel_compatible=True):
    response = HttpResponse(content_type=CSV_TYPE)
    filename = report.filename('csv')
    if excel_compatible:
        response.write('\ufeff')  # Excel recognizes UTF-8 when opening the CSV directly.
    else:
        filename = f'{filename.removesuffix(".csv")}-utf8.csv'
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    scope = report.scope
    metadata = (
        report.title,
        f'ID {scope.sponsor_id}' if scope.sponsor_id else 'All sponsors',
        f'ID {scope.driver_id}' if scope.driver_id else 'All drivers',
        report.generated_at.isoformat(timespec='seconds'),
        report.date_range,
    )
    writer = csv.writer(response)
    writer.writerow(
        (
            *report.headings,
            'Report name',
            'Sponsor filter',
            'Driver filter',
            'Generated (UTC)',
            'Date range',
        )
    )
    for row in report.rows:
        writer.writerow(_safe_csv_cell(value) for value in (*row, *metadata))
    writer.writerow((*report.total, *metadata))
    return response


def table_csv_response(*, title, headings, rows, filters, filename):
    """A report table as an Excel-friendly CSV, with the filters on every row.

    `filters` is a sequence of (label, value) pairs describing the scope, so a
    row copied out of the file still says which report and filters it came from.
    """
    response = HttpResponse(content_type=CSV_TYPE)
    response.write('\ufeff')  # Excel recognizes UTF-8 when opening the CSV directly.
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    generated_at = datetime.now(UTC).isoformat(timespec='seconds')
    metadata = (title, *(value for _, value in filters), generated_at)
    writer = csv.writer(response)
    writer.writerow((*headings, 'Report name', *(label for label, _ in filters), 'Generated (UTC)'))
    for row in rows:
        writer.writerow(_safe_csv_cell(value) for value in (*row, *metadata))
    return response


def date_range_label(start, end):
    if not start and not end:
        return 'All dates'
    if start and end:
        return f'{start.isoformat()} to {end.isoformat()}'
    return f'From {start.isoformat()}' if start else f'Through {end.isoformat()}'


def sales_utf8_csv_response(report):
    return sales_csv_response(report, excel_compatible=False)


def sales_xlsx_response(report):
    output = BytesIO()
    with Workbook(output, {'in_memory': True}) as workbook:
        sheet = workbook.add_worksheet('Sales report')
        header = workbook.add_format({'bold': True, 'bg_color': '#E1EFE8'})
        bold = workbook.add_format({'bold': True})
        formats = [
            workbook.add_format({'num_format': XLSX_FORMATS[kind]}) for kind in report.numeric_kinds
        ]
        total_formats = [
            workbook.add_format({'bold': True, 'num_format': XLSX_FORMATS[kind]})
            for kind in report.numeric_kinds
        ]
        date = workbook.add_format({'num_format': 'yyyy-mm-dd hh:mm:ss'})
        numeric_start = report.label_count
        sheet.set_column(0, numeric_start - 1, 28)
        sheet.set_column(numeric_start, len(report.headings) - 1, 23)
        sheet.write_string(0, 0, report.title, bold)
        sheet.write_string(1, 0, 'Generated (UTC)')
        sheet.write_datetime(1, 1, report.generated_at.replace(tzinfo=None), date)
        sheet.write_string(2, 0, 'Sponsor')
        sheet.write_string(
            2, 1, f'ID {report.scope.sponsor_id}' if report.scope.sponsor_id else 'All sponsors'
        )
        if report.scope.group_by == GROUP_DRIVER:
            sheet.write_string(3, 0, 'Driver')
            sheet.write_string(
                3, 1, f'ID {report.scope.driver_id}' if report.scope.driver_id else 'All drivers'
            )
        sheet.write_string(4, 0, 'Dates')
        sheet.write_string(4, 1, report.date_range)
        header_row = 5
        sheet.write_row(header_row, 0, report.headings, header)
        sheet.freeze_panes(header_row + 1, 0)
        for index, row in enumerate([*report.rows, report.total], start=header_row + 1):
            is_total = index == header_row + len(report.rows) + 1
            for column, value in enumerate(row[:numeric_start]):
                # Explicit text cells keep names and usernames inert, including formula-like strings.
                sheet.write_string(index, column, value, bold if is_total else None)
            for column, value in enumerate(row[numeric_start:]):
                style = (total_formats if is_total else formats)[column]
                sheet.write_number(index, numeric_start + column, value, style)
    output.seek(0)
    return FileResponse(
        output, as_attachment=True, filename=report.filename('xlsx'), content_type=XLSX_TYPE
    )
