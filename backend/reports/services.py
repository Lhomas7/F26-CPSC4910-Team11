from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.db.models.functions import Coalesce
from rest_framework.exceptions import ValidationError

from accounts.models import SponsorCompany
from drivers.models import Driver, DriverSponsorMembership

from .models import CompletedSale

GROUP_SPONSOR = 'sponsor'
GROUP_DRIVER = 'driver'
GROUP_CHOICES = (GROUP_SPONSOR, GROUP_DRIVER)
VIEW_SUMMARY = 'summary'
VIEW_DETAIL = 'detail'
VIEW_CHOICES = (VIEW_SUMMARY, VIEW_DETAIL)


@dataclass(frozen=True)
class SalesReportScope:
    group_by: str
    sponsor_id: int | None
    driver_id: int | None
    # Summary groups sales into one row per sponsor or driver; detail lists each sale.
    view: str = VIEW_SUMMARY
    # Inclusive calendar dates, compared with the sale's completion date in UTC.
    start_date: date | None = None
    end_date: date | None = None


def _positive_id(params, name):
    raw = params.get(name)
    if raw in (None, ''):
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValidationError({name: 'Enter a positive integer.'}) from None
    if value < 1:
        raise ValidationError({name: 'Enter a positive integer.'})
    return value


def _date(params, name):
    raw = params.get(name)
    if raw in (None, ''):
        return None
    try:
        return date.fromisoformat(raw)
    except (TypeError, ValueError):
        raise ValidationError({name: 'Enter a date as YYYY-MM-DD.'}) from None


def parse_sales_report_scope(params):
    group_by = params.get('group_by')
    if group_by not in GROUP_CHOICES:
        raise ValidationError({'group_by': 'Choose sponsor or driver.'})
    sponsor_id = _positive_id(params, 'sponsor_id')
    driver_id = _positive_id(params, 'driver_id')
    view = params.get('view') or VIEW_SUMMARY
    if view not in VIEW_CHOICES:
        raise ValidationError({'view': 'Choose summary or detail.'})
    start_date = _date(params, 'start_date')
    end_date = _date(params, 'end_date')
    if start_date and end_date and start_date > end_date:
        raise ValidationError({'end_date': 'Choose an end date on or after the start date.'})

    if sponsor_id and not SponsorCompany.objects.filter(pk=sponsor_id).exists():
        raise ValidationError({'sponsor_id': 'Choose an existing sponsor organization.'})
    if driver_id and group_by != GROUP_DRIVER:
        raise ValidationError({'driver_id': 'Driver scope is only available for sales by Driver.'})
    # A Driver can be chosen on its own, covering their sales with every sponsor,
    # or together with a sponsor they belong to or bought from.
    if driver_id and not sponsor_id and not Driver.objects.filter(pk=driver_id).exists():
        raise ValidationError({'driver_id': 'Choose an existing Driver.'})
    if (
        driver_id
        and sponsor_id
        and not Driver.objects.filter(pk=driver_id)
        .filter(
            _in_sponsor(sponsor_id),
        )
        .exists()
    ):
        raise ValidationError({'driver_id': 'Choose a Driver from the selected sponsor.'})

    return SalesReportScope(group_by, sponsor_id, driver_id, view, start_date, end_date)


def scoped_sales(scope):
    """Completed sales inside the report's sponsor, driver, and date filters."""
    # A cancelled order was refunded, so it is no longer a sale.
    sales = CompletedSale.objects.filter(cancelled_at__isnull=True)
    if scope.sponsor_id:
        sales = sales.filter(sponsor_id=scope.sponsor_id)
    if scope.driver_id:
        sales = sales.filter(driver_id=scope.driver_id)
    if scope.start_date:
        sales = sales.filter(completed_at__date__gte=scope.start_date)
    if scope.end_date:
        sales = sales.filter(completed_at__date__lte=scope.end_date)
    return sales


def sales_report_detail_queryset(scope):
    """One row per completed sale, ordered the same way as the summary groups."""
    ordering = ['sponsor__name', 'sponsor_id']
    if scope.group_by == GROUP_DRIVER:
        ordering += ['driver__name', 'driver_id']
    return (
        scoped_sales(scope)
        .values(
            'id',
            'reference',
            'completed_at',
            'gross_amount_usd',
            'project_share_usd',
            'sponsor_id',
            'sponsor__name',
            'driver_id',
            'driver__name',
            'driver__user__username',
        )
        .order_by(*ordering, 'completed_at', 'id')
    )


def sales_report_queryset(scope):
    sales = scoped_sales(scope)

    if scope.group_by == GROUP_SPONSOR:
        return (
            sales.values(
                'sponsor_id',
                'sponsor__name',
            )
            .annotate(
                sale_count=Count('id'),
                gross_sales_usd=Sum('gross_amount_usd'),
                project_share_usd=Sum('project_share_usd'),
            )
            .order_by('sponsor__name', 'sponsor_id')
        )

    return (
        sales.values(
            'driver_id',
            'driver__name',
            'driver__user__username',
            'sponsor_id',
            'sponsor__name',
        )
        .annotate(
            sale_count=Count('id'),
            gross_sales_usd=Sum('gross_amount_usd'),
            project_share_usd=Sum('project_share_usd'),
        )
        .order_by('sponsor__name', 'driver__name', 'driver_id')
    )


def sales_report_summary(scope):
    return scoped_sales(scope).aggregate(
        sale_count=Count('id'),
        gross_sales_usd=Coalesce(Sum('gross_amount_usd'), Decimal('0.00')),
        project_share_usd=Coalesce(Sum('project_share_usd'), Decimal('0.0000')),
    )


def _in_sponsor(sponsor_id):
    """Drivers currently with the sponsor, or who bought from it in the past."""
    return Q(
        memberships__sponsor_id=sponsor_id,
        memberships__status__in=DriverSponsorMembership.ACTIVE_STATUSES,
    ) | Q(completed_sales__sponsor_id=sponsor_id)


def report_options(sponsor_id=None):
    """Sponsor choices, plus every Driver, or only one sponsor's Drivers."""
    sponsors = SponsorCompany.objects.order_by('name', 'id').values('id', 'name')
    drivers = Driver.objects.all()
    if sponsor_id is not None:
        if not SponsorCompany.objects.filter(pk=sponsor_id).exists():
            raise ValidationError({'sponsor_id': 'Choose an existing sponsor organization.'})
        drivers = drivers.filter(_in_sponsor(sponsor_id)).distinct()
    return sponsors, drivers.select_related('user').order_by('name', 'id')
