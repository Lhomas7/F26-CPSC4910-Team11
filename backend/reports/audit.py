"""Audit log report: one normalized list over every audited state change.

The four required audit categories live in separate models. `audit_rows`
reads them through one interface so the admin report (any or all sponsors)
and the sponsor report (forced to the sponsor's own organization) share one
query path and can never disagree about scoping.

Scoping a report to a sponsor organization:
- Driver applications and point changes carry the sponsor directly.
- Password changes and login attempts belong to a user, so they are shown
  when that user is (or was) a driver with a membership in the organization.
  Memberships are never deleted, so a rejected or dropped driver's history
  stays visible to the sponsor. The admin report also includes the
  organization's own sponsor users.
- A failed sign-in for a username that doesn't exist has no user, so it is
  only ever shown on the admin report across all sponsors.
"""

from dataclasses import dataclass
from datetime import UTC, date

from django.db.models import Q
from rest_framework.exceptions import ValidationError

from accounts.models import (
    AdminImpersonationEvent,
    LoginAttempt,
    PasswordChangeEvent,
    SponsorCompany,
)
from drivers.models import DriverStatusChange, PointTransaction

from .services import _date, _positive_id

APPLICATIONS = 'applications'
POINTS = 'points'
PASSWORDS = 'passwords'
LOGINS = 'logins'
VIEW_AS = 'view_as'
ALL = 'all'

CATEGORY_LABELS = {
    APPLICATIONS: 'Driver applications',
    POINTS: 'Point changes',
    PASSWORDS: 'Password changes',
    LOGINS: 'Login attempts',
    VIEW_AS: 'View As sessions',
}
SPONSOR_CATEGORIES = (APPLICATIONS, POINTS, PASSWORDS, LOGINS)
ADMIN_CATEGORIES = (*SPONSOR_CATEGORIES, VIEW_AS)

HEADINGS = (
    'Date (UTC)',
    'Category',
    'Sponsor',
    'User',
    'Performed by',
    'Action',
    'Points',
    'Reason',
    'Result',
)


@dataclass(frozen=True)
class AuditScope:
    category: str
    sponsor: SponsorCompany | None
    start_date: date | None
    end_date: date | None
    # Admin reports also cover the sponsor's own users and unknown usernames.
    admin: bool = False

    @property
    def categories(self):
        allowed = ADMIN_CATEGORIES if self.admin else SPONSOR_CATEGORIES
        return allowed if self.category == ALL else (self.category,)


def parse_audit_scope(params, *, sponsor=None, admin=False):
    """Read report filters. A sponsor's own organization is passed in, never read."""
    allowed = ADMIN_CATEGORIES if admin else SPONSOR_CATEGORIES
    category = params.get('category') or ALL
    if category != ALL and category not in allowed:
        raise ValidationError({'category': f'Choose one of: {", ".join((ALL, *allowed))}.'})
    start_date = _date(params, 'start_date')
    end_date = _date(params, 'end_date')
    if start_date and end_date and start_date > end_date:
        raise ValidationError({'end_date': 'Choose an end date on or after the start date.'})
    if admin:
        sponsor_id = _positive_id(params, 'sponsor_id')
        if sponsor_id:
            sponsor = SponsorCompany.objects.filter(pk=sponsor_id).first()
            if sponsor is None:
                raise ValidationError({'sponsor_id': 'Choose an existing sponsor organization.'})
    return AuditScope(category, sponsor, start_date, end_date, admin)


def _dated(queryset, field, scope):
    if scope.start_date:
        queryset = queryset.filter(**{f'{field}__date__gte': scope.start_date})
    if scope.end_date:
        queryset = queryset.filter(**{f'{field}__date__lte': scope.end_date})
    return queryset


def _person(user, fallback='System'):
    if user is None:
        return fallback
    return user.get_full_name() or user.get_username()


def _user_scope(scope, prefix='user'):
    """Users whose own events (passwords, logins) a sponsor scope covers."""
    condition = Q(**{f'{prefix}__driver_profile__memberships__sponsor': scope.sponsor})
    if scope.admin:
        condition |= Q(**{f'{prefix}__sponsor_account__company': scope.sponsor})
    return condition


def _row(
    when,
    category,
    *,
    sponsor='',
    user='',
    actor='',
    action='',
    points=None,
    reason='',
    success=None,
):
    return {
        'date': when,
        'category': category,
        'category_label': CATEGORY_LABELS[category],
        'sponsor': sponsor,
        'user': user,
        'actor': actor,
        'action': action,
        'points': points,
        'reason': reason,
        'success': success,
    }


def _applications(scope):
    changes = DriverStatusChange.objects.select_related('driver', 'sponsor', 'changed_by_user')
    if scope.sponsor:
        changes = changes.filter(sponsor=scope.sponsor)
    for change in _dated(changes, 'changed_at', scope):
        yield _row(
            change.changed_at,
            APPLICATIONS,
            sponsor=change.sponsor.name,
            user=change.driver.name,
            actor=_person(change.changed_by_user),
            action=change.get_action_display(),
            reason=change.reason,
        )


def _points(scope):
    entries = PointTransaction.all_objects.select_related(
        'driver', 'sponsor', 'changed_by_user', 'undone_by_user'
    )
    if scope.sponsor:
        entries = entries.filter(sponsor=scope.sponsor)
    for entry in _dated(entries, 'changed_at', scope):
        purchase = (
            entry.driver.user_id is not None and entry.changed_by_user_id == entry.driver.user_id
        )
        action = 'Purchase' if purchase else 'Adjustment'
        if entry.undone_at:
            action += f' (undone by {_person(entry.undone_by_user)})'
        yield _row(
            entry.changed_at,
            POINTS,
            sponsor=entry.sponsor.name,
            user=entry.driver.name,
            actor=_person(entry.changed_by_user),
            action=action,
            points=entry.point_change,
            reason=entry.reason,
        )


def _passwords(scope):
    events = PasswordChangeEvent.objects.select_related('user', 'changed_by')
    if scope.sponsor:
        events = events.filter(_user_scope(scope)).distinct()
    sponsor_name = scope.sponsor.name if scope.sponsor else ''
    for event in _dated(events, 'created_at', scope):
        yield _row(
            event.created_at,
            PASSWORDS,
            sponsor=sponsor_name,
            user=event.username,
            actor=_person(event.changed_by, fallback=''),
            action=event.get_change_type_display(),
        )


def _logins(scope):
    attempts = LoginAttempt.objects.all()
    if scope.sponsor:
        attempts = attempts.filter(_user_scope(scope)).distinct()
    elif not scope.admin:
        # Defensive: a sponsor report always has a sponsor.
        attempts = attempts.none()
    sponsor_name = scope.sponsor.name if scope.sponsor else ''
    for attempt in _dated(attempts, 'timestamp', scope):
        yield _row(
            attempt.timestamp,
            LOGINS,
            sponsor=sponsor_name,
            user=attempt.username,
            action='Sign-in attempt',
            success=attempt.successful,
        )


def _view_as(scope):
    events = AdminImpersonationEvent.objects.select_related('admin', 'target')
    if scope.sponsor:
        events = events.filter(_user_scope(scope, prefix='target')).distinct()
    sponsor_name = scope.sponsor.name if scope.sponsor else ''
    for event in _dated(events, 'created_at', scope):
        yield _row(
            event.created_at,
            VIEW_AS,
            sponsor=sponsor_name,
            user=_person(event.target, fallback='Deleted user'),
            actor=_person(event.admin, fallback='Deleted user'),
            action=(
                f'{event.get_action_display()} ({event.get_target_role_display()}, '
                f'by {event.get_impersonator_role_display().lower()})'
            ),
            reason=event.reason,
        )


READERS = {
    APPLICATIONS: _applications,
    POINTS: _points,
    PASSWORDS: _passwords,
    LOGINS: _logins,
    VIEW_AS: _view_as,
}


def audit_rows(scope):
    """Every audit row in scope, newest first."""
    rows = [row for category in scope.categories for row in READERS[category](scope)]
    rows.sort(key=lambda row: row['date'], reverse=True)
    return rows


def serialize_row(row):
    return {**row, 'date': row['date'].isoformat()}


def result_label(row):
    if row['success'] is None:
        return ''
    return 'Success' if row['success'] else 'Failure'


def export_row(row):
    return (
        row['date'].astimezone(UTC).strftime('%Y-%m-%d %H:%M:%S'),
        row['category_label'],
        row['sponsor'],
        row['user'],
        row['actor'],
        row['action'],
        '' if row['points'] is None else row['points'],
        row['reason'],
        result_label(row),
    )
