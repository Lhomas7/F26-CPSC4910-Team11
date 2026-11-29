"""Order status after checkout: shipping, delivery, and cancellation with a refund."""

import logging

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from accounts.models import Notification
from catalog.models import Redemption

logger = logging.getLogger(__name__)

STATUS_WORDS = dict(Redemption.STATUS_CHOICES)


class OrderStatusConflict(APIException):
    status_code = 409
    default_detail = 'This order can no longer be changed that way.'
    default_code = 'order_status_conflict'


def _order_label(redemption):
    return f'Order #{redemption.pk}'


def _notify_driver(redemption, message):
    try:
        Notification.objects.create(
            user=redemption.driver.user, category=Notification.REWARD_PURCHASE, message=message
        )
    except Exception:
        logger.exception('Could not record an order status notification.')


def _locked(queryset, redemption_id):
    # Lock the order so a cancel and a "shipped" click cannot both win.
    return (
        queryset.select_for_update(of=('self',))
        .select_related('driver__user', 'sale')
        .get(pk=redemption_id)
    )


@transaction.atomic
def cancel_redemption(*, queryset, redemption_id, actor):
    """Cancel a placed order: refund its points and drop the sale from reports.

    `queryset` is the caller's scope of orders they may see, so another
    driver's or organization's order is a DoesNotExist (404) here.
    """
    # Imported here: drivers.services imports the catalog cart service.
    from drivers.services.points import refund_driver_points

    redemption = _locked(queryset, redemption_id)
    if redemption.status != Redemption.PLACED:
        raise OrderStatusConflict(
            f'{_order_label(redemption)} is {STATUS_WORDS[redemption.status].lower()} '
            'and can no longer be cancelled.'
        )

    now = timezone.now()
    balance = None
    if redemption.total_points > 0:
        balance = refund_driver_points(
            driver=redemption.driver,
            sponsor_id=redemption.sponsor_id,
            points=redemption.total_points,
            reason=f'{_order_label(redemption)} cancelled: points refunded',
        ).balance
    redemption.status = Redemption.CANCELLED
    redemption.status_changed_at = now
    redemption.status_changed_by = actor
    redemption.save(update_fields=['status', 'status_changed_at', 'status_changed_by'])
    sale = redemption.sale
    sale.cancelled_at = now
    sale.save(update_fields=['cancelled_at'])

    if actor is None or actor.pk != redemption.driver.user_id:
        points = f'{redemption.total_points:,} points' if redemption.total_points else 'No points'
        message = (
            f'{_order_label(redemption)} was cancelled by your sponsor. '
            f'{points} were returned to your balance.'
        )
        transaction.on_commit(lambda: _notify_driver(redemption, message), robust=True)
    return redemption, balance


@transaction.atomic
def set_redemption_status(*, queryset, redemption_id, status, actor):
    """Move an order forward: placed to shipped or delivered, shipped to delivered."""
    if status not in (Redemption.SHIPPED, Redemption.DELIVERED):
        raise ValidationError({'status': 'Choose shipped or delivered.'})
    redemption = _locked(queryset, redemption_id)
    if redemption.status == status:
        return redemption
    if status not in Redemption.NEXT_STATUSES.get(redemption.status, ()):
        raise OrderStatusConflict(
            f'{_order_label(redemption)} is {STATUS_WORDS[redemption.status].lower()} '
            f'and cannot be marked {STATUS_WORDS[status].lower()}.'
        )
    redemption.status = status
    redemption.status_changed_at = timezone.now()
    redemption.status_changed_by = actor
    redemption.save(update_fields=['status', 'status_changed_at', 'status_changed_by'])
    message = f'{_order_label(redemption)} was marked {STATUS_WORDS[status].lower()}.'
    transaction.on_commit(lambda: _notify_driver(redemption, message), robust=True)
    return redemption
