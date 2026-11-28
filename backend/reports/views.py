from decimal import Decimal

from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import AdminAccount, MFAEnrolled

from .exports import (
    build_sales_export,
    sales_csv_response,
    sales_utf8_csv_response,
    sales_xlsx_response,
)
from .invoice_exports import (
    invoice_csv_response,
    invoice_data,
    invoice_html_response,
    invoice_pdf_response,
)
from .invoices import build_invoice, parse_invoice_scope
from .print_exports import sales_html_response, sales_pdf_response
from .services import (
    VIEW_DETAIL,
    parse_sales_report_scope,
    report_options,
    sales_report_detail_queryset,
    sales_report_queryset,
    sales_report_summary,
)

# Filters shared by the report and its export.
SCOPE_PARAMS = {'group_by', 'sponsor_id', 'driver_id', 'view', 'start_date', 'end_date'}


def _money(value, places):
    quantum = Decimal('1').scaleb(-places)
    return format(Decimal(value).quantize(quantum), f'.{places}f')


def _detail_row(row):
    return {
        'id': row['id'],
        'reference': row['reference'],
        'completed_at': row['completed_at'].isoformat(),
        'gross_sales_usd': _money(row['gross_amount_usd'], 2),
        'project_share_usd': _money(row['project_share_usd'], 4),
        'sponsor': {'id': row['sponsor_id'], 'name': row['sponsor__name']},
        'driver': {
            'id': row['driver_id'],
            'name': row['driver__name'],
            'username': row['driver__user__username'],
        },
    }


class ReportPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 100


class AdminReportView(APIView):
    permission_classes = [IsAuthenticated, AdminAccount, MFAEnrolled]


@method_decorator(never_cache, name='dispatch')
class SalesReportExportView(AdminReportView):
    def get(self, request):
        unknown = request.query_params.keys() - SCOPE_PARAMS - {'file_format'}
        if unknown:
            raise ValidationError(
                {key: 'This query parameter is not supported.' for key in sorted(unknown)}
            )
        exporters = {
            'csv': sales_csv_response,
            'csv-utf8': sales_utf8_csv_response,
            'xlsx': sales_xlsx_response,
            'pdf': sales_pdf_response,
            'html': sales_html_response,
        }
        exporter = exporters.get(request.query_params.get('file_format'))
        if exporter is None:
            raise ValidationError({'file_format': 'Choose csv, csv-utf8, xlsx, pdf, or html.'})
        scope = parse_sales_report_scope(request.query_params)
        return exporter(build_sales_export(scope))


@method_decorator(never_cache, name='dispatch')
class SalesReportOptionsView(AdminReportView):
    def get(self, request):
        unknown = request.query_params.keys() - {'sponsor_id'}
        if unknown:
            raise ValidationError(
                {key: 'This query parameter is not supported.' for key in sorted(unknown)}
            )
        raw_sponsor_id = request.query_params.get('sponsor_id')
        sponsor_id = None
        if raw_sponsor_id not in (None, ''):
            try:
                sponsor_id = int(raw_sponsor_id)
            except (TypeError, ValueError):
                raise ValidationError({'sponsor_id': 'Enter a positive integer.'}) from None
            if sponsor_id < 1:
                raise ValidationError({'sponsor_id': 'Enter a positive integer.'})
        sponsors, drivers = report_options(sponsor_id)
        return Response(
            {
                'sponsors': list(sponsors),
                'drivers': [
                    {
                        'id': driver.pk,
                        'name': driver.name,
                        'username': driver.user.get_username(),
                    }
                    for driver in drivers
                ],
            }
        )


@method_decorator(never_cache, name='dispatch')
class SalesReportView(AdminReportView):
    def get(self, request):
        unknown = request.query_params.keys() - SCOPE_PARAMS - {'page', 'page_size'}
        if unknown:
            raise ValidationError(
                {key: 'This query parameter is not supported.' for key in sorted(unknown)}
            )
        scope = parse_sales_report_scope(request.query_params)
        summary = sales_report_summary(scope)
        detail = scope.view == VIEW_DETAIL
        rows = sales_report_detail_queryset(scope) if detail else sales_report_queryset(scope)
        paginator = ReportPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        results = []
        for row in page:
            if detail:
                results.append(_detail_row(row))
                continue
            result = {
                'sale_count': row['sale_count'],
                'gross_sales_usd': _money(row['gross_sales_usd'], 2),
                'project_share_usd': _money(row['project_share_usd'], 4),
            }
            if scope.group_by == 'sponsor':
                result['sponsor'] = {
                    'id': row['sponsor_id'],
                    'name': row['sponsor__name'],
                }
            else:
                result.update(
                    {
                        'driver': {
                            'id': row['driver_id'],
                            'name': row['driver__name'],
                            'username': row['driver__user__username'],
                        },
                        'sponsor': {
                            'id': row['sponsor_id'],
                            'name': row['sponsor__name'],
                        },
                    }
                )
            results.append(result)

        response = paginator.get_paginated_response(results)
        response.data.update(
            {
                'scope': {
                    'group_by': scope.group_by,
                    'sponsor_id': scope.sponsor_id,
                    'driver_id': scope.driver_id,
                    'view': scope.view,
                    'start_date': scope.start_date.isoformat() if scope.start_date else None,
                    'end_date': scope.end_date.isoformat() if scope.end_date else None,
                },
                'summary': {
                    'sale_count': summary['sale_count'],
                    'gross_sales_usd': _money(summary['gross_sales_usd'], 2),
                    'project_share_usd': _money(summary['project_share_usd'], 4),
                    'project_share_rate_percent': '1.00',
                },
            }
        )
        return response


INVOICE_PARAMS = {'sponsor_id', 'start_date', 'end_date'}


def _refuse_unknown(params, allowed):
    unknown = params.keys() - allowed
    if unknown:
        raise ValidationError(
            {key: 'This query parameter is not supported.' for key in sorted(unknown)}
        )


@method_decorator(never_cache, name='dispatch')
class InvoiceView(AdminReportView):
    """One sponsor's invoice: purchased items and prices, grouped by Driver."""

    def get(self, request):
        _refuse_unknown(request.query_params, INVOICE_PARAMS)
        return Response(invoice_data(build_invoice(parse_invoice_scope(request.query_params))))


@method_decorator(never_cache, name='dispatch')
class InvoiceExportView(AdminReportView):
    def get(self, request):
        _refuse_unknown(request.query_params, INVOICE_PARAMS | {'file_format'})
        exporters = {
            'csv': invoice_csv_response,
            'pdf': invoice_pdf_response,
            'html': invoice_html_response,
        }
        exporter = exporters.get(request.query_params.get('file_format'))
        if exporter is None:
            raise ValidationError({'file_format': 'Choose csv, pdf, or html.'})
        return exporter(build_invoice(parse_invoice_scope(request.query_params)))
