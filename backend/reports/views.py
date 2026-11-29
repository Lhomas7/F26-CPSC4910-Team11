from decimal import Decimal

from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import AdminAccount, MFAEnrolled, SponsorAccount

from . import audit, points
from .exports import (
    build_sales_export,
    date_range_label,
    sales_csv_response,
    sales_utf8_csv_response,
    sales_xlsx_response,
    table_csv_response,
)
from .invoice_exports import (
    invoice_csv_response,
    invoice_data,
    invoice_html_response,
    invoice_pdf_response,
)
from .invoices import build_invoice, build_invoices, parse_invoice_scope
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
        return Response(invoice_data(_build_invoices(request.query_params)))


def _build_invoices(params):
    """One sponsor's invoice, or every sponsor's when sponsor_id=all."""
    scope = parse_invoice_scope(params)
    return build_invoice(scope) if scope.sponsor is not None else build_invoices(scope)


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
        return exporter(_build_invoices(request.query_params))


AUDIT_PARAMS = {'category', 'start_date', 'end_date'}


class SponsorReportView(APIView):
    """A report about the requesting sponsor's own organization only.

    The organization always comes from the signed-in sponsor account, so no
    query parameter can point a sponsor at another organization's data. An
    administrator using View As Sponsor arrives here as that sponsor.
    """

    permission_classes = [IsAuthenticated, SponsorAccount, MFAEnrolled]

    def sponsor(self):
        return self.request.user.sponsor_account.company


class AuditReportMixin:
    admin = False

    def allowed_params(self):
        return AUDIT_PARAMS | {'sponsor_id'} if self.admin else AUDIT_PARAMS

    def audit_scope(self):
        sponsor = None if self.admin else self.sponsor()
        return audit.parse_audit_scope(self.request.query_params, sponsor=sponsor, admin=self.admin)

    def scope_data(self, scope):
        return {
            'category': scope.category,
            'sponsor_id': scope.sponsor.pk if scope.sponsor else None,
            'sponsor_name': scope.sponsor.name if scope.sponsor else None,
            'start_date': scope.start_date.isoformat() if scope.start_date else None,
            'end_date': scope.end_date.isoformat() if scope.end_date else None,
        }

    def report(self, request):
        _refuse_unknown(request.query_params, self.allowed_params() | {'page', 'page_size'})
        scope = self.audit_scope()
        rows = audit.audit_rows(scope)
        paginator = ReportPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        response = paginator.get_paginated_response([audit.serialize_row(row) for row in page])
        response.data.update(
            {
                'scope': self.scope_data(scope),
                'categories': [
                    {'value': value, 'label': audit.CATEGORY_LABELS[value]}
                    for value in (
                        audit.ADMIN_CATEGORIES if self.admin else audit.SPONSOR_CATEGORIES
                    )
                ],
            }
        )
        return response

    def export(self, request):
        _refuse_unknown(request.query_params, self.allowed_params() | {'file_format'})
        if request.query_params.get('file_format') != 'csv':
            raise ValidationError({'file_format': 'Choose csv.'})
        scope = self.audit_scope()
        rows = audit.audit_rows(scope)
        name = 'audit-log'
        if scope.category != audit.ALL:
            name += f'-{scope.category}'
        if scope.sponsor and self.admin:
            name += f'-sponsor-{scope.sponsor.pk}'
        if scope.start_date:
            name += f'-from-{scope.start_date.isoformat()}'
        if scope.end_date:
            name += f'-to-{scope.end_date.isoformat()}'
        category = (
            'All categories'
            if scope.category == audit.ALL
            else audit.CATEGORY_LABELS[scope.category]
        )
        return table_csv_response(
            title='Audit Log',
            headings=audit.HEADINGS,
            rows=[audit.export_row(row) for row in rows],
            filters=(
                ('Sponsor filter', scope.sponsor.name if scope.sponsor else 'All sponsors'),
                ('Category filter', category),
                ('Date range', date_range_label(scope.start_date, scope.end_date)),
            ),
            filename=f'{name}-{timezone.now():%Y-%m-%d}.csv',
        )


@method_decorator(never_cache, name='dispatch')
class AdminAuditReportView(AuditReportMixin, AdminReportView):
    admin = True

    def get(self, request):
        return self.report(request)


@method_decorator(never_cache, name='dispatch')
class AdminAuditReportExportView(AuditReportMixin, AdminReportView):
    admin = True

    def get(self, request):
        return self.export(request)


@method_decorator(never_cache, name='dispatch')
class SponsorAuditReportView(AuditReportMixin, SponsorReportView):
    def get(self, request):
        return self.report(request)


@method_decorator(never_cache, name='dispatch')
class SponsorAuditReportExportView(AuditReportMixin, SponsorReportView):
    def get(self, request):
        return self.export(request)


POINT_REPORT_PARAMS = {'driver_id', 'start_date', 'end_date'}


@method_decorator(never_cache, name='dispatch')
class SponsorPointReportOptionsView(SponsorReportView):
    """Drivers the point tracking report can be narrowed to, including former ones."""

    def get(self, request):
        _refuse_unknown(request.query_params, set())
        return Response(
            {
                'drivers': [
                    {
                        'id': driver.pk,
                        'name': driver.name,
                        'username': driver.user.get_username() if driver.user else '',
                        'status': status,
                    }
                    for driver, status in points.report_drivers(self.sponsor())
                ]
            }
        )


@method_decorator(never_cache, name='dispatch')
class SponsorPointReportView(SponsorReportView):
    def get(self, request):
        _refuse_unknown(request.query_params, POINT_REPORT_PARAMS)
        scope = points.parse_point_report_scope(request.query_params, self.sponsor())
        groups = points.point_tracking_report(scope)
        return Response(
            {
                'scope': {
                    'sponsor_name': scope.sponsor.name,
                    'driver_id': scope.driver.pk if scope.driver else None,
                    'start_date': scope.start_date.isoformat() if scope.start_date else None,
                    'end_date': scope.end_date.isoformat() if scope.end_date else None,
                },
                'summary': points.report_summary(groups),
                'drivers': [points.serialize_group(group) for group in groups],
            }
        )


@method_decorator(never_cache, name='dispatch')
class SponsorPointReportExportView(SponsorReportView):
    def get(self, request):
        _refuse_unknown(request.query_params, POINT_REPORT_PARAMS | {'file_format'})
        if request.query_params.get('file_format') != 'csv':
            raise ValidationError({'file_format': 'Choose csv.'})
        scope = points.parse_point_report_scope(request.query_params, self.sponsor())
        groups = points.point_tracking_report(scope)
        name = 'driver-point-tracking'
        if scope.driver:
            name += f'-driver-{scope.driver.pk}'
        if scope.start_date:
            name += f'-from-{scope.start_date.isoformat()}'
        if scope.end_date:
            name += f'-to-{scope.end_date.isoformat()}'
        return table_csv_response(
            title='Driver Point Tracking',
            headings=points.HEADINGS,
            rows=list(points.export_rows(groups)),
            filters=(
                ('Sponsor', scope.sponsor.name),
                ('Driver filter', scope.driver.name if scope.driver else 'All drivers'),
                ('Date range', date_range_label(scope.start_date, scope.end_date)),
            ),
            filename=f'{name}-{timezone.now():%Y-%m-%d}.csv',
        )
