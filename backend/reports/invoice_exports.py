"""JSON, CSV, HTML, and PDF forms of a sponsor invoice, or of every sponsor's invoices.

Each exporter takes an Invoice (one sponsor) or SponsorInvoices (sponsor_id=all).
The all-sponsor forms repeat the single-sponsor section for each organization
and add the combined totals.
"""

import csv
from datetime import UTC
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from xml.sax.saxutils import escape

from django.http import FileResponse, HttpResponse
from django.template.loader import render_to_string
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    KeepTogether,
    LongTable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    TableStyle,
)

from .exports import CSV_TYPE, _safe_csv_cell
from .invoices import SponsorInvoices


def _usd(value):
    return format(value, '.2f')


def _fee(value):
    """Round the final displayed fee to cents without changing the audit amount."""
    return format(value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP), '.2f')


def _when(value):
    return value.astimezone(UTC).strftime('%Y-%m-%d %H:%M')


def invoice_data(invoice):
    """The invoice as the API returns it. Money is a string with two decimals."""
    if isinstance(invoice, SponsorInvoices):
        scope = invoice.scope
        return {
            'sponsor': None,
            'all_sponsors': True,
            'start_date': scope.start_date.isoformat() if scope.start_date else None,
            'end_date': scope.end_date.isoformat() if scope.end_date else None,
            'generated_at': invoice.generated_at.isoformat(timespec='seconds'),
            'sale_count': invoice.sale_count,
            'total_usd': _usd(invoice.total_usd),
            'fee_rate_percent': str(invoice.fee_rate_percent),
            'total_fee_usd': format(invoice.total_fee_usd, '.4f'),
            'invoices': [invoice_data(one) for one in invoice.invoices],
        }
    scope = invoice.scope
    return {
        'sponsor': {'id': scope.sponsor.pk, 'name': scope.sponsor.name},
        'start_date': scope.start_date.isoformat() if scope.start_date else None,
        'end_date': scope.end_date.isoformat() if scope.end_date else None,
        'generated_at': invoice.generated_at.isoformat(timespec='seconds'),
        'sale_count': invoice.sale_count,
        'total_usd': _usd(invoice.total_usd),
        'fee_rate_percent': str(invoice.fee_rate_percent),
        'total_fee_usd': format(invoice.total_fee_usd, '.4f'),
        'drivers': [
            {
                'driver': {'id': group.driver_id, 'name': group.name, 'username': group.username},
                'sale_count': group.sale_count,
                'subtotal_usd': _usd(group.subtotal_usd),
                'fee_usd': format(group.fee_usd, '.4f'),
                'items': [
                    {
                        'reference': line.reference,
                        'completed_at': line.completed_at.isoformat(),
                        'product_name': line.product_name,
                        'unit_price_usd': _usd(line.unit_price_usd),
                        'quantity': line.quantity,
                        'line_total_usd': _usd(line.line_total_usd),
                    }
                    for line in group.lines
                ],
            }
            for group in invoice.drivers
        ],
    }


CSV_HEADINGS = (
    'Driver',
    'Username',
    'Sale reference',
    'Completed (UTC)',
    'Item',
    'Unit price (USD)',
    'Quantity',
    'Line total (USD)',
)


def invoice_csv_response(invoice):
    response = HttpResponse(content_type=CSV_TYPE)
    response.write('﻿')  # Excel recognizes UTF-8 when opening the CSV directly.
    response['Content-Disposition'] = f'attachment; filename="{invoice.filename("csv")}"'
    writer = csv.writer(response)
    if isinstance(invoice, SponsorInvoices):
        writer.writerow(('Invoices', 'All sponsors'))
        writer.writerow(('Period', invoice.period))
        writer.writerow(('Generated (UTC)', invoice.generated_at.isoformat(timespec='seconds')))
        writer.writerow(('Sponsors invoiced', len(invoice.invoices)))
        writer.writerow(('Completed sales', invoice.sale_count))
        writer.writerow(('Total sales (USD)', _usd(invoice.total_usd)))
        writer.writerow(('Total fee due (USD)', _fee(invoice.total_fee_usd)))
        if not invoice.invoices:
            writer.writerow(())
            writer.writerow(('No completed sales in this period.',))
        for one in invoice.invoices:
            writer.writerow(())
            writer.writerow(())
            _write_invoice_csv(writer, one)
        return response
    _write_invoice_csv(writer, invoice)
    return response


def _write_invoice_csv(writer, invoice):
    writer.writerow(('Invoice', invoice.scope.sponsor.name))
    writer.writerow(('Period', invoice.period))
    writer.writerow(('Generated (UTC)', invoice.generated_at.isoformat(timespec='seconds')))
    writer.writerow(())
    # The summary block: what was sold and what fee is due on it.
    writer.writerow(('Completed sales', invoice.sale_count))
    writer.writerow(('Total sales (USD)', _usd(invoice.total_usd)))
    writer.writerow(('Fee rate', f'{invoice.fee_rate_percent}%'))
    writer.writerow(('Total fee due (USD)', _fee(invoice.total_fee_usd)))
    writer.writerow(())
    writer.writerow(CSV_HEADINGS)
    for group in invoice.drivers:
        for line in group.lines:
            writer.writerow(
                _safe_csv_cell(value)
                for value in (
                    group.name,
                    group.username,
                    line.reference,
                    _when(line.completed_at),
                    line.product_name,
                    _usd(line.unit_price_usd),
                    line.quantity,
                    _usd(line.line_total_usd),
                )
            )
        writer.writerow(
            (
                _safe_csv_cell(f'Subtotal: {group.name}'),
                '',
                '',
                '',
                '',
                '',
                '',
                _usd(group.subtotal_usd),
            )
        )
        writer.writerow(
            (
                _safe_csv_cell(f'Fee ({invoice.fee_rate_percent}%): {group.name}'),
                '',
                '',
                '',
                '',
                '',
                '',
                _fee(group.fee_usd),
            )
        )
    writer.writerow(('Invoice total', '', '', '', '', '', '', _usd(invoice.total_usd)))
    writer.writerow(
        (
            f'Total fee due ({invoice.fee_rate_percent}%)',
            '',
            '',
            '',
            '',
            '',
            '',
            _fee(invoice.total_fee_usd),
        )
    )


def _print_context(invoice):
    return {
        'sponsor': invoice.scope.sponsor.name,
        'period': invoice.period,
        'generated': invoice.generated_at.strftime('%Y-%m-%d %H:%M:%S UTC'),
        'sale_count': invoice.sale_count,
        'total': _usd(invoice.total_usd),
        'fee_rate': invoice.fee_rate_percent,
        'total_fee': _fee(invoice.total_fee_usd),
        'drivers': [
            {
                'name': group.name,
                'username': group.username,
                'sale_count': group.sale_count,
                'subtotal': _usd(group.subtotal_usd),
                'fee': _fee(group.fee_usd),
                'lines': [
                    {
                        'reference': line.reference,
                        'completed': _when(line.completed_at),
                        'item': line.product_name,
                        'unit_price': _usd(line.unit_price_usd),
                        'quantity': line.quantity,
                        'line_total': _usd(line.line_total_usd),
                    }
                    for line in group.lines
                ],
            }
            for group in invoice.drivers
        ],
    }


def invoice_html_response(invoice):
    if isinstance(invoice, SponsorInvoices):
        context = {
            'title': 'Invoices: all sponsors',
            'invoices': [_print_context(one) for one in invoice.invoices],
            'combined': {
                'period': invoice.period,
                'sponsor_count': len(invoice.invoices),
                'sale_count': invoice.sale_count,
                'total': _usd(invoice.total_usd),
                'fee_rate': invoice.fee_rate_percent,
                'total_fee': _fee(invoice.total_fee_usd),
            },
        }
    else:
        single = _print_context(invoice)
        context = {'title': f'Invoice: {single["sponsor"]}', 'invoices': [single]}
    html = render_to_string('reports/invoice_export.html', context)
    return HttpResponse(
        html,
        content_type='text/html; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename="{invoice.filename("html")}"'},
    )


def _pdf_styles():
    body = ParagraphStyle('Invoice body', fontName='Helvetica', fontSize=9, leading=12)
    heading = ParagraphStyle('Invoice heading', parent=body, fontName='Helvetica-Bold')
    return {
        'body': body,
        'number': ParagraphStyle('Invoice number', parent=body, alignment=TA_RIGHT),
        'heading': heading,
        'section': ParagraphStyle('Invoice section', parent=heading, fontSize=12, leading=16),
        'title': ParagraphStyle(
            'Invoice title', parent=heading, fontSize=22, leading=27, spaceAfter=10
        ),
    }


def _invoice_story(context, width, styles):
    """The flowables for one sponsor's invoice."""
    body, number, heading = styles['body'], styles['number'], styles['heading']
    section, title = styles['section'], styles['title']
    content = [Paragraph(escape(f'Invoice: {context["sponsor"]}'), title)]
    for label, value in (
        ('Period', context['period']),
        ('Completed sales', f'{context["sale_count"]:,}'),
        ('Generated', context['generated']),
    ):
        content.append(Paragraph(f'<b>{escape(label)}:</b> {escape(value)}', body))
    content.append(Spacer(1, 10))
    summary = LongTable(
        [
            [Paragraph(label, heading) for label in ('Total sales', 'Fee rate', 'Total fee due')],
            [
                Paragraph(f'${context["total"]}', body),
                Paragraph(f'{context["fee_rate"]}%', body),
                Paragraph(f'<b>${context["total_fee"]}</b>', body),
            ],
        ],
        colWidths=[width / 3] * 3,
        hAlign='LEFT',
    )
    summary.setStyle(
        TableStyle(
            [
                ('BOX', (0, 0), (-1, -1), 0.75, colors.HexColor('#709080')),
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e1efe8')),
                ('TOPPADDING', (0, 0), (-1, -1), 6),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ]
        )
    )
    content.extend([summary, Spacer(1, 14)])
    if not context['drivers']:
        content.append(Paragraph('No completed sales in this period.', body))

    widths = (0.20, 0.14, 0.32, 0.12, 0.08, 0.14)
    labels = ('Sale', 'Completed (UTC)', 'Item', 'Unit price', 'Qty', 'Line total')
    for group in context['drivers']:
        rows = [[Paragraph(label, heading) for label in labels]]
        for line in group['lines']:
            rows.append(
                [
                    Paragraph(escape(line['reference']), body),
                    Paragraph(escape(line['completed']), body),
                    Paragraph(escape(line['item']), body),
                    Paragraph(f'${line["unit_price"]}', number),
                    Paragraph(str(line['quantity']), number),
                    Paragraph(f'${line["line_total"]}', number),
                ]
            )
        rows.append(
            [
                Paragraph('Subtotal', heading),
                '',
                '',
                '',
                '',
                Paragraph(f'<b>${group["subtotal"]}</b>', number),
            ]
        )
        rows.append(
            [
                Paragraph(f'Fee ({context["fee_rate"]}%)', heading),
                '',
                '',
                '',
                '',
                Paragraph(f'<b>${group["fee"]}</b>', number),
            ]
        )
        table = LongTable(
            rows,
            colWidths=[width * fraction for fraction in widths],
            repeatRows=1,
            hAlign='LEFT',
        )
        table.setStyle(
            TableStyle(
                [
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e1efe8')),
                    ('BACKGROUND', (0, -2), (-1, -1), colors.HexColor('#e1efe8')),
                    ('LINEABOVE', (0, -2), (-1, -2), 0.75, colors.HexColor('#709080')),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('TOPPADDING', (0, 0), (-1, -1), 5),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
                ]
            )
        )
        driver_heading = f'{group["name"]} (@{group["username"]})'
        content.extend(
            [
                KeepTogether([Paragraph(escape(driver_heading), section), Spacer(1, 4)]),
                table,
                Spacer(1, 14),
            ]
        )
    content.append(Paragraph(f'<b>Invoice total:</b> ${context["total"]}', section))
    content.append(
        Paragraph(
            f'<b>Total fee due ({context["fee_rate"]}%):</b> ${context["total_fee"]}', section
        )
    )
    return content


def invoice_pdf_response(invoice):
    combined = isinstance(invoice, SponsorInvoices)
    invoices = invoice.invoices if combined else [invoice]
    title_text = 'Invoices: all sponsors' if combined else f'Invoice: {invoice.scope.sponsor.name}'
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=letter,
        title=title_text,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=42,
    )
    styles = _pdf_styles()
    content = []
    if combined:
        # A cover page with the combined totals, then one invoice per sponsor.
        content.append(Paragraph(escape(title_text), styles['title']))
        for label, value in (
            ('Period', invoice.period),
            ('Sponsors invoiced', f'{len(invoices):,}'),
            ('Completed sales', f'{invoice.sale_count:,}'),
            ('Total sales', f'${_usd(invoice.total_usd)}'),
            (f'Total fee due ({invoice.fee_rate_percent}%)', f'${_fee(invoice.total_fee_usd)}'),
            ('Generated', invoice.generated_at.strftime('%Y-%m-%d %H:%M:%S UTC')),
        ):
            content.append(Paragraph(f'<b>{escape(label)}:</b> {escape(value)}', styles['body']))
        if not invoices:
            content.append(Spacer(1, 10))
            content.append(Paragraph('No completed sales in this period.', styles['body']))
    for one in invoices:
        if content:
            content.append(PageBreak())
        content.extend(_invoice_story(_print_context(one), document.width, styles))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(colors.HexColor('#45564d'))
        canvas.setFont('Helvetica', 9)
        canvas.drawString(doc.leftMargin, 23, title_text)
        canvas.drawRightString(doc.pagesize[0] - doc.rightMargin, 23, f'Page {doc.page}')
        canvas.restoreState()

    document.build(content, onFirstPage=footer, onLaterPages=footer)
    output.seek(0)
    return FileResponse(
        output, as_attachment=True, filename=invoice.filename('pdf'), content_type='application/pdf'
    )
