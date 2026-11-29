from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone

from accounts.models import SponsorCompany
from accounts.services.notify import notify_point_change, notify_sponsors_of_point_change
from drivers.models import Driver, DriverSponsorMembership, PointTransaction

from .reasons import MAX_REASON_LENGTH, normalize_reason

MAX_POINT_ADJUSTMENT = 1_000_000
MAX_POINT_REASON_LENGTH = MAX_REASON_LENGTH


class PointAdjustmentError(ValueError):
    """A safe, field-specific error raised by the point domain service."""

    def __init__(self, field, message, *, code):
        super().__init__(message)
        self.field = field
        self.message = message
        self.code = code


@dataclass(frozen=True)
class PointAdjustmentResult:
    transaction: PointTransaction
    balance: int


def _validated_point_change(value):
    # bool is an int subclass, but accepting True as one point is surprising.
    if isinstance(value, bool) or not isinstance(value, int):
        raise PointAdjustmentError(
            'point_change',
            'Enter a whole-number point adjustment.',
            code='invalid_amount',
        )
    if value == 0:
        raise PointAdjustmentError(
            'point_change',
            'Point adjustments cannot be zero.',
            code='zero_amount',
        )
    if abs(value) > MAX_POINT_ADJUSTMENT:
        raise PointAdjustmentError(
            'point_change',
            f'Point adjustments cannot exceed {MAX_POINT_ADJUSTMENT:,} points.',
            code='amount_too_large',
        )
    return value


def _check_sponsor_limits(value, sponsor_id):
    """Hold one adjustment inside the organization's own per-transaction bounds."""
    minimum, maximum = SponsorCompany.objects.values_list(
        'min_points_per_transaction', 'max_points_per_transaction'
    ).get(pk=sponsor_id)
    amount = abs(value)
    if minimum is not None and amount < minimum:
        raise PointAdjustmentError(
            'point_change',
            f'This organization requires each point change to be at least {minimum:,} points.',
            code='amount_below_minimum',
        )
    if maximum is not None and amount > maximum:
        raise PointAdjustmentError(
            'point_change',
            f'This organization limits each point change to {maximum:,} points.',
            code='amount_above_maximum',
        )


def _normalized_reason(value):
    return normalize_reason(
        value,
        subject='this point adjustment',
        error=lambda code, message: PointAdjustmentError('reason', message, code=code),
    )


def _sponsor_company_id(user):
    if not user or not user.is_authenticated or not user.is_active:
        raise PointAdjustmentError(
            'detail',
            'An active sponsor account is required.',
            code='not_sponsor',
        )
    sponsor_account = getattr(user, 'sponsor_account', None)
    if sponsor_account is None:
        raise PointAdjustmentError(
            'detail',
            'Only sponsor accounts can adjust driver points.',
            code='not_sponsor',
        )
    return sponsor_account.company_id


def _acting_company_id(user, on_behalf_of_company_id):
    """The organization a point change is recorded against.

    Sponsors always act for their own organization. Only an administrator may
    name another one, which is how bulk uploads award points for any organization.
    """
    if on_behalf_of_company_id is None:
        return _sponsor_company_id(user)
    if not user or not user.is_authenticated or not user.is_active or not user.is_staff:
        raise PointAdjustmentError(
            'detail',
            'Only an administrator can adjust points on behalf of an organization.',
            code='not_sponsor',
        )
    return on_behalf_of_company_id


@transaction.atomic
def adjust_driver_points(
    *, driver, changed_by_user, point_change, reason, on_behalf_of_company_id=None
):
    """Create one authorized adjustment and return its resulting balance.

    Locking the driver serializes balance-changing operations performed through
    this service, preventing concurrent deductions from spending the same
    points. All application point changes must pass through this function.
    """
    point_change = _validated_point_change(point_change)
    reason = _normalized_reason(reason)
    sponsor_id = _acting_company_id(changed_by_user, on_behalf_of_company_id)
    _check_sponsor_limits(point_change, sponsor_id)
    return _apply_point_change(driver, sponsor_id, point_change, reason, changed_by_user)


@transaction.atomic
def award_automated_points(*, driver, sponsor_id, point_change, reason):
    """Record a scheduled point change with no person as its actor.

    Used by recurring point rules. The same per-transaction limits, approved
    membership check, balance floor and alerts apply as for a sponsor's change;
    point history shows the actor as "Automated".
    """
    point_change = _validated_point_change(point_change)
    reason = _normalized_reason(reason)
    _check_sponsor_limits(point_change, sponsor_id)
    return _apply_point_change(driver, sponsor_id, point_change, reason, None)


def _apply_point_change(driver, sponsor_id, point_change, reason, changed_by_user):
    """Lock the driver, check membership and balance, then record and announce."""
    driver_id = driver.pk if isinstance(driver, Driver) else driver
    try:
        locked_driver = Driver.objects.select_for_update().get(pk=driver_id)
    except (Driver.DoesNotExist, TypeError, ValueError):
        raise PointAdjustmentError(
            'driver',
            'The selected driver does not exist.',
            code='driver_not_found',
        ) from None

    membership_status = (
        DriverSponsorMembership.objects.filter(driver=locked_driver, sponsor_id=sponsor_id)
        .values_list('status', flat=True)
        .first()
    )
    if membership_status not in DriverSponsorMembership.ACTIVE_STATUSES:
        raise PointAdjustmentError(
            'driver',
            'Sponsors can only adjust points for drivers in their organization.',
            code='driver_outside_company',
        )

    if membership_status != DriverSponsorMembership.APPROVED:
        raise PointAdjustmentError(
            'driver',
            'Points can only be adjusted for approved drivers.',
            code='driver_not_approved',
        )

    current_balance = locked_driver.point_balance_for(sponsor_id)
    resulting_balance = current_balance + point_change
    if resulting_balance < 0:
        raise PointAdjustmentError(
            'point_change',
            f'This deduction exceeds the driver’s current balance of {current_balance}.',
            code='insufficient_points',
        )
    sponsor_name = SponsorCompany.objects.values_list('name', flat=True).get(pk=sponsor_id)

    entry = PointTransaction.objects.create(
        driver=locked_driver,
        sponsor_id=sponsor_id,
        changed_by_user=changed_by_user,
        point_change=point_change,
        reason=reason,
    )
    # Alert only once the change is committed, so a delivery failure can never
    # undo the adjustment and a rolled-back adjustment never sends an alert.
    # robust=True logs a failing alert and still runs the next one.
    transaction.on_commit(
        lambda: notify_point_change(
            locked_driver,
            point_change,
            reason,
            resulting_balance,
            sponsor_name,
        ),
        robust=True,
    )
    transaction.on_commit(
        lambda: notify_sponsors_of_point_change(
            locked_driver, sponsor_id, point_change, reason, resulting_balance, changed_by_user
        ),
        robust=True,
    )
    return PointAdjustmentResult(transaction=entry, balance=resulting_balance)


@transaction.atomic
def spend_driver_points(*, driver, sponsor_id, point_cost, reason):
    """Deduct points a driver spends on one sponsor's rewards, with the driver as actor.

    Only that sponsor's balance counts: points from another sponsor never cover
    the cost. Shares the locking and balance check of adjust_driver_points. The
    caller sends any notification, since a sponsor-change alert would be misleading.
    """
    point_change = _validated_point_change(-point_cost)
    reason = _normalized_reason(reason)
    driver_id = driver.pk if isinstance(driver, Driver) else driver
    locked_driver = Driver.objects.select_for_update().get(pk=driver_id)
    if not DriverSponsorMembership.objects.filter(
        driver=locked_driver,
        sponsor_id=sponsor_id,
        status=DriverSponsorMembership.APPROVED,
    ).exists():
        raise PointAdjustmentError(
            'driver',
            'Only approved drivers with a sponsor can spend points.',
            code='driver_not_approved',
        )

    current_balance = locked_driver.point_balance_for(sponsor_id)
    resulting_balance = current_balance + point_change
    if resulting_balance < 0:
        raise PointAdjustmentError(
            'point_change',
            f'This purchase needs {point_cost:,} points, but your balance with this '
            f'sponsor is {current_balance:,}.',
            code='insufficient_points',
        )

    entry = PointTransaction.objects.create(
        driver=locked_driver,
        sponsor_id=sponsor_id,
        changed_by_user=locked_driver.user,
        point_change=point_change,
        reason=reason,
    )
    return PointAdjustmentResult(transaction=entry, balance=resulting_balance)


def refund_driver_points(*, driver, sponsor_id, points, reason):
    """Return points from a cancelled order to the sponsor balance they came from.

    The driver is the actor, as for the purchase itself, so the refund counts
    as purchase activity: sponsors cannot undo it and per-change limits do not
    apply. It works even if the driver has since left the sponsor. The caller
    sends any notification. Call inside a transaction.
    """
    point_change = _validated_point_change(points)
    reason = _normalized_reason(reason)
    driver_id = driver.pk if isinstance(driver, Driver) else driver
    locked_driver = Driver.objects.select_for_update().get(pk=driver_id)
    entry = PointTransaction.objects.create(
        driver=locked_driver,
        sponsor_id=sponsor_id,
        changed_by_user=locked_driver.user,
        point_change=point_change,
        reason=reason,
    )
    return PointAdjustmentResult(
        transaction=entry, balance=locked_driver.point_balance_for(sponsor_id)
    )


def is_purchase(entry):
    """Whether a point change is the driver spending points on rewards.

    Purchases are recorded with the driver as the actor; every other change is
    an adjustment made by a sponsor or an administrator.
    """
    return entry.changed_by_user_id == entry.driver.user_id


def can_undo(entry):
    """Whether a point change is a sponsor's adjustment that may still be undone.

    Undoing a purchase would hand back points for a reward already ordered.
    """
    return entry.undone_at is None and not is_purchase(entry)


@transaction.atomic
def undo_point_adjustment(*, transaction_id, changed_by_user):
    """Undo one of the sponsor organization's point adjustments.

    The adjustment is marked undone, so it no longer counts toward the balance
    or appears in history, but the row stays for auditing. Undoing an award the
    driver has already spent would leave a negative balance, so it is refused.
    Returns the driver's resulting balance with that sponsor.
    """
    company_id = _sponsor_company_id(changed_by_user)
    entry = (
        PointTransaction.objects.select_related('driver')
        .filter(pk=transaction_id, sponsor_id=company_id)
        .first()
    )
    if entry is None:
        raise PointAdjustmentError(
            'detail', 'That point change was not found.', code='transaction_not_found'
        )
    # Lock the driver first, as every balance change does, then re-read the row.
    Driver.objects.select_for_update().get(pk=entry.driver_id)
    entry = PointTransaction.all_objects.select_for_update().select_related('driver').get(
        pk=entry.pk
    )
    if entry.undone_at is not None:
        raise PointAdjustmentError(
            'detail', 'That point change was already undone.', code='already_undone'
        )
    if not can_undo(entry):
        raise PointAdjustmentError(
            'detail',
            'Reward purchases cannot be undone here.',
            code='not_an_adjustment',
        )
    if not DriverSponsorMembership.objects.filter(
        driver_id=entry.driver_id,
        sponsor_id=company_id,
        status__in=DriverSponsorMembership.ACTIVE_STATUSES,
    ).exists():
        raise PointAdjustmentError(
            'detail', 'That point change was not found.', code='transaction_not_found'
        )

    balance = entry.driver.point_balance_for(company_id) - entry.point_change
    if balance < 0:
        raise PointAdjustmentError(
            'detail',
            'The driver has already spent these points, so this award cannot be undone.',
            code='insufficient_points',
        )
    entry.undone_at = timezone.now()
    entry.undone_by_user = changed_by_user
    entry.save(update_fields=['undone_at', 'undone_by_user'])
    return balance
