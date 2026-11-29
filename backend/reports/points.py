"""Sponsor report: Driver Point Tracking.

For one sponsor organization, groups point changes by driver. Each group
shows the driver's current point total with that organization and every
change in the date range: its date, points, who made it and the reason.

Who made the change:
- a sponsor user or administrator: their name
- a purchase: recorded with the driver as the actor, shown as the driver
- an automated award (no actor): "Automated"

Undone adjustments are left out because they no longer count toward the
balance; the audit log report still lists them.
"""

from dataclasses import dataclass
from datetime import UTC, date

from rest_framework.exceptions import ValidationError

from accounts.models import SponsorCompany
from drivers.models import Driver, DriverSponsorMembership, PointTransaction

from .services import _date, _positive_id

AUTOMATED = 'Automated'
TYPE_ADJUSTMENT = 'adjustment'
TYPE_PURCHASE = 'purchase'
TYPE_AUTOMATED = 'automated'
TYPE_LABELS = {
    TYPE_ADJUSTMENT: 'Adjustment',
    TYPE_PURCHASE: 'Purchase',
    TYPE_AUTOMATED: 'Automated award',
}

HEADINGS = (
    'Driver',
    'Username',
    'Total points',
    'Date (UTC)',
    'Point change',
    'Type',
    'Changed by',
    'Reason',
)


@dataclass(frozen=True)
class PointReportScope:
    sponsor: SponsorCompany
    driver: Driver | None
    start_date: date | None
    end_date: date | None


def report_drivers(sponsor):
    """Every driver who has applied to or belonged to the organization."""
    statuses = DriverSponsorMembership.objects.filter(sponsor=sponsor)
    status_by_driver = dict(statuses.values_list('driver_id', 'status'))
    drivers = (
        Driver.objects.filter(pk__in=status_by_driver).select_related('user').order_by('name', 'id')
    )
    return [(driver, status_by_driver[driver.pk]) for driver in drivers]


def parse_point_report_scope(params, sponsor):
    driver_id = _positive_id(params, 'driver_id')
    start_date = _date(params, 'start_date')
    end_date = _date(params, 'end_date')
    if start_date and end_date and start_date > end_date:
        raise ValidationError({'end_date': 'Choose an end date on or after the start date.'})
    driver = None
    if driver_id:
        driver = (
            Driver.objects.filter(pk=driver_id, memberships__sponsor=sponsor)
            .select_related('user')
            .first()
        )
        if driver is None:
            raise ValidationError({'driver_id': 'Choose a driver from your organization.'})
    return PointReportScope(sponsor, driver, start_date, end_date)


def _person(user):
    return user.get_full_name() or user.get_username()


def _change_type(entry, driver):
    if entry.changed_by_user_id is None:
        return TYPE_AUTOMATED
    if driver.user_id is not None and entry.changed_by_user_id == driver.user_id:
        return TYPE_PURCHASE
    return TYPE_ADJUSTMENT


def _change(entry, driver):
    kind = _change_type(entry, driver)
    return {
        'id': entry.pk,
        'date': entry.changed_at,
        'points': entry.point_change,
        'type': kind,
        'type_label': TYPE_LABELS[kind],
        'changed_by': (
            AUTOMATED
            if kind == TYPE_AUTOMATED
            else driver.name
            if kind == TYPE_PURCHASE
            else _person(entry.changed_by_user)
        ),
        'reason': entry.reason,
    }


def point_tracking_report(scope):
    """Driver groups, each with its current total and its changes in range.

    With all drivers, approved drivers are always listed (even with no
    changes in range); pending and former drivers only when they have changes.
    """
    sponsor = scope.sponsor
    if scope.driver:
        status = (
            DriverSponsorMembership.objects.filter(driver=scope.driver, sponsor=sponsor)
            .values_list('status', flat=True)
            .first()
        )
        drivers = [(scope.driver, status)]
    else:
        drivers = report_drivers(sponsor)

    entries = PointTransaction.objects.filter(
        sponsor=sponsor, driver__in=[driver for driver, _ in drivers]
    ).select_related('changed_by_user')
    totals = {}
    for entry in entries.values('driver_id', 'point_change'):
        totals[entry['driver_id']] = totals.get(entry['driver_id'], 0) + entry['point_change']
    in_range = entries
    if scope.start_date:
        in_range = in_range.filter(changed_at__date__gte=scope.start_date)
    if scope.end_date:
        in_range = in_range.filter(changed_at__date__lte=scope.end_date)
    changes_by_driver = {}
    for entry in in_range.order_by('-changed_at', '-id'):
        changes_by_driver.setdefault(entry.driver_id, []).append(entry)

    groups = []
    for driver, status in drivers:
        changes = [_change(entry, driver) for entry in changes_by_driver.get(driver.pk, [])]
        if not scope.driver and not changes and status != DriverSponsorMembership.APPROVED:
            continue
        groups.append(
            {
                'driver': {
                    'id': driver.pk,
                    'name': driver.name,
                    'username': driver.user.get_username() if driver.user else '',
                    'status': status,
                },
                'total_points': totals.get(driver.pk, 0),
                'period_change': sum(change['points'] for change in changes),
                'changes': changes,
            }
        )
    return groups


def report_summary(groups):
    changes = [change for group in groups for change in group['changes']]
    return {
        'driver_count': len(groups),
        'change_count': len(changes),
        'points_added': sum(change['points'] for change in changes if change['points'] > 0),
        'points_removed': -sum(change['points'] for change in changes if change['points'] < 0),
    }


def serialize_group(group):
    return {
        **group,
        'changes': [{**change, 'date': change['date'].isoformat()} for change in group['changes']],
    }


def export_rows(groups):
    for group in groups:
        driver = group['driver']
        labels = (driver['name'], driver['username'], group['total_points'])
        if not group['changes']:
            yield (*labels, '', '', '', '', 'No point changes in this period')
            continue
        for change in group['changes']:
            yield (
                *labels,
                change['date'].astimezone(UTC).strftime('%Y-%m-%d %H:%M:%S'),
                change['points'],
                change['type_label'],
                change['changed_by'],
                change['reason'],
            )
