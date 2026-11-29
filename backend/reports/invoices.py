"""Sponsor invoices: every completed sale in a period, itemized and grouped by Driver."""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist
from rest_framework.exceptions import ValidationError

from accounts.models import SponsorCompany

from .models import PROJECT_SHARE_RATE, CompletedSale
from .services import _date, _positive_id

CENT = Decimal('0.01')
# Shown for a sale recorded without item snapshots, such as local demo data.
UNITEMIZED_LABEL = 'Purchase (items not itemized)'


@dataclass(frozen=True)
class InvoiceScope:
    sponsor: SponsorCompany
    start_date: date | None = None
    end_date: date | None = None


@dataclass(frozen=True)
class InvoiceLine:
    reference: str
    completed_at: datetime
    product_name: str
    unit_price_usd: Decimal
    quantity: int

    @property
    def line_total_usd(self):
        return (self.unit_price_usd * self.quantity).quantize(CENT)


@dataclass
class DriverInvoice:
    driver_id: int
    name: str
    username: str
    lines: list[InvoiceLine] = field(default_factory=list)
    sale_count: int = 0
    # The recorded sale amounts, which are what the sponsor owes for.
    subtotal_usd: Decimal = Decimal('0.00')
    # The project's fee on this driver's purchases: the 1% share stored on each
    # sale, kept to four places so per-driver fees add up exactly.
    fee_usd: Decimal = Decimal('0.0000')


@dataclass(frozen=True)
class Invoice:
    scope: InvoiceScope
    generated_at: datetime
    drivers: list[DriverInvoice]

    @property
    def sale_count(self):
        return sum(driver.sale_count for driver in self.drivers)

    @property
    def total_usd(self):
        return sum((driver.subtotal_usd for driver in self.drivers), Decimal('0.00'))

    @property
    def total_fee_usd(self):
        """What the sponsor owes the project: every driver's fee added together."""
        return sum((driver.fee_usd for driver in self.drivers), Decimal('0.0000'))

    @property
    def fee_rate_percent(self):
        return (PROJECT_SHARE_RATE * 100).quantize(Decimal('0.01'))

    @property
    def period(self):
        start, end = self.scope.start_date, self.scope.end_date
        if start and end:
            return f'{start.isoformat()} to {end.isoformat()}'
        if start:
            return f'From {start.isoformat()}'
        return f'Through {end.isoformat()}' if end else 'All dates'

    def filename(self, extension):
        name = f'invoice-sponsor-{self.scope.sponsor.pk}'
        if self.scope.start_date:
            name += f'-from-{self.scope.start_date.isoformat()}'
        if self.scope.end_date:
            name += f'-to-{self.scope.end_date.isoformat()}'
        return f'{name}-{self.generated_at:%Y-%m-%d}.{extension}'


def parse_invoice_scope(params):
    sponsor_id = _positive_id(params, 'sponsor_id')
    if sponsor_id is None:
        raise ValidationError({'sponsor_id': 'Choose a sponsor organization.'})
    sponsor = SponsorCompany.objects.filter(pk=sponsor_id).first()
    if sponsor is None:
        raise ValidationError({'sponsor_id': 'Choose an existing sponsor organization.'})
    start_date = _date(params, 'start_date')
    end_date = _date(params, 'end_date')
    if start_date and end_date and start_date > end_date:
        raise ValidationError({'end_date': 'Choose an end date on or after the start date.'})
    return InvoiceScope(sponsor, start_date, end_date)


def _sale_lines(sale):
    try:
        items = list(sale.redemption.items.all())
    except ObjectDoesNotExist:
        items = []
    if not items:
        return [
            InvoiceLine(
                sale.reference, sale.completed_at, UNITEMIZED_LABEL, sale.gross_amount_usd, 1
            )
        ]
    return [
        InvoiceLine(
            sale.reference,
            sale.completed_at,
            item.product_name,
            item.unit_price_usd,
            item.quantity,
        )
        for item in sorted(items, key=lambda item: item.pk)
    ]


def build_invoice(scope):
    """Itemize the sponsor's completed sales, using the prices snapshotted at checkout."""
    sales = CompletedSale.objects.filter(sponsor=scope.sponsor, cancelled_at__isnull=True)
    if scope.start_date:
        sales = sales.filter(completed_at__date__gte=scope.start_date)
    if scope.end_date:
        sales = sales.filter(completed_at__date__lte=scope.end_date)
    sales = (
        sales.select_related('driver__user', 'redemption')
        .prefetch_related('redemption__items')
        .order_by('driver__name', 'driver_id', 'completed_at', 'id')
    )
    drivers = {}
    for sale in sales:
        group = drivers.get(sale.driver_id)
        if group is None:
            group = drivers[sale.driver_id] = DriverInvoice(
                sale.driver_id, sale.driver.name, sale.driver.user.get_username()
            )
        group.lines.extend(_sale_lines(sale))
        group.sale_count += 1
        group.subtotal_usd += sale.gross_amount_usd
        group.fee_usd += sale.project_share_usd
    return Invoice(scope, datetime.now(UTC), list(drivers.values()))
