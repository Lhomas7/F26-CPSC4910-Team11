import logging
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.core import signing
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import QuerySet
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from reports.models import CompletedSale
from rest_framework.exceptions import APIException, ValidationError

from accounts.models import SponsorCompany
from accounts.services.notify import notify_reward_purchase
from catalog.models import CancelledCheckout, CartItem, CatalogProduct, Redemption, RedemptionItem
from catalog.pricing import point_cost
from drivers.models import Driver

from .access import driver_catalog_scope

logger = logging.getLogger(__name__)

# A provider price fetched this recently is trusted without another request.
LIVE_CHECK_FRESH_FOR = timedelta(minutes=1)


@dataclass(frozen=True)
class Cart:
    sponsor: SponsorCompany
    point_balance: int
    items: QuerySet[CartItem]

    @property
    def total_points(self):
        rate = self.sponsor.points_per_dollar
        return sum(point_cost(item.product.price_usd, rate) for item in self.items)


def _cart_items(scope):
    # Filter by the active sponsor as well as the driver: each sponsor's
    # rewards stay in the cart but appear only while shopping that catalog.
    return CartItem.objects.filter(
        driver_id=scope.driver_id,
        product__sponsor_id=scope.company_id,
    ).select_related('product')


def get_cart(*, user, session=None):
    """The driver's cart, including rewards that have since become unavailable."""
    scope = driver_catalog_scope(user, session)
    return Cart(
        sponsor=SponsorCompany.objects.get(pk=scope.company_id),
        point_balance=user.driver_profile.point_balance_for(scope.company_id),
        items=_cart_items(scope),
    )


def cart_product_ids(*, user, session=None):
    """Product IDs in the driver's cart, for marking catalog cards."""
    scope = driver_catalog_scope(user, session)
    return set(_cart_items(scope).values_list('product_id', flat=True))


def add_to_cart(*, user, product_id, session=None):
    """Add a reward to the driver's cart. Returns (item, created).

    Adding a reward already in the cart is not an error: it returns the
    existing item so a double click or retry is harmless.
    """
    scope = driver_catalog_scope(user, session)
    # Scope before lookup: another organization's ID looks just like a missing ID.
    product = get_object_or_404(scope.restrict(CatalogProduct.objects.all()), pk=product_id)
    existing = CartItem.objects.filter(driver_id=scope.driver_id, product=product).first()
    if existing:
        return existing, False
    if not product.is_available:
        raise ValidationError(
            {'product_id': 'This reward is not available right now.'},
            code='product_unavailable',
        )
    try:
        with transaction.atomic():
            return CartItem.objects.create(driver_id=scope.driver_id, product=product), True
    except IntegrityError:
        # A concurrent request added it first.
        return CartItem.objects.get(driver_id=scope.driver_id, product=product), False


@dataclass(frozen=True)
class LiveCheck:
    """What the live provider check found, for telling the driver."""

    price_changed: list[str]
    provider_stale: bool

    def as_dict(self):
        return {'price_changed': self.price_changed, 'provider_stale': self.provider_stale}


def _refresh_live(products):
    """Fetch the provider's current price and suitability for provider products.

    Runs before any row lock: a slow provider must never hold the cart lock.
    A product synced within LIVE_CHECK_FRESH_FOR is trusted as-is. When the
    provider is unreachable the stored details stand and `provider_stale` is set.
    """
    from catalog.content_policy import ProductNotGeneralAudience
    from catalog.providers import LIVE_CHECK_TIMEOUT_SECONDS, ProductProviderError

    from .provider_import import refresh_provider_product

    changed, stale = [], False
    cutoff = timezone.now() - LIVE_CHECK_FRESH_FOR
    for product in products:
        if product.provider != 'fake_store':
            continue
        if product.last_synced_at is not None and product.last_synced_at > cutoff:
            continue
        try:
            fresh = refresh_provider_product(
                product_id=product.pk, timeout=LIVE_CHECK_TIMEOUT_SECONDS
            )
        except ProductNotGeneralAudience:
            # Now marked unavailable; the normal availability checks take over.
            continue
        except (ProductProviderError, DjangoValidationError, Http404):
            logger.info('Live price check failed for product %s; using stored details.', product.pk)
            stale = True
            continue
        if fresh.price_usd != product.price_usd:
            changed.append(fresh.name)
    return LiveCheck(price_changed=changed, provider_stale=stale)


def check_live_product(*, user, product_id, session=None):
    """Live-check one reward the driver is about to add. A missing ID is left to add_to_cart."""
    scope = driver_catalog_scope(user, session)
    products = scope.restrict(CatalogProduct.objects.all()).filter(pk=product_id)
    return _refresh_live(list(products))


def check_live_cart(*, user, session=None):
    """Live-check every reward in the driver's cart before the review is signed."""
    scope = driver_catalog_scope(user, session)
    return _refresh_live([item.product for item in _cart_items(scope)])


def remove_from_cart(*, user, product_id, session=None):
    """Remove a reward from the driver's cart. Removing a missing item is a 404."""
    scope = driver_catalog_scope(user, session)
    item = get_object_or_404(_cart_items(scope), product_id=product_id)
    item.delete()


def clear_cart(driver, sponsor_id):
    """Empty a driver's cart for one sponsor, e.g. when they leave that organization."""
    CartItem.objects.filter(driver=driver, product__sponsor_id=sponsor_id).delete()


def empty_cart(*, user, session=None):
    """Remove the active sponsor's rewards from the driver's cart. An empty cart is fine."""
    scope = driver_catalog_scope(user, session)
    _cart_items(scope).delete()


@dataclass(frozen=True)
class Purchase:
    items: list[str]
    points_spent: int
    point_balance: int
    redemption_id: int
    reference: str
    line_items: list
    completed_at: object
    replayed: bool = False


class ReviewChanged(APIException):
    status_code = 409
    default_detail = 'Your cart or pricing changed. Review it again before purchasing.'
    default_code = 'review_changed'


class CheckoutCancelled(APIException):
    status_code = 409
    default_detail = 'This purchase attempt was cancelled. Review your cart before starting again.'
    default_code = 'checkout_cancelled'


def _locked_items(scope):
    items = list(_cart_items(scope).select_for_update(of=('self',)))
    products = {product.pk: product for product in CatalogProduct.objects.select_for_update().filter(
        pk__in=[item.product_id for item in items]
    ).order_by('pk')}
    for item in items:
        item.product = products[item.product_id]
    return items


def _review_payload(driver, sponsor, items):
    return {
        'driver': driver.pk, 'sponsor': sponsor.pk,
        'rate': sponsor.points_per_dollar, 'balance': driver.point_balance_for(sponsor.pk),
        'items': [[item.pk, item.product_id, str(item.product.price_usd),
                   item.product.is_available, item.product.name] for item in items],
    }


@transaction.atomic
def review_cart(*, user, session=None):
    scope = driver_catalog_scope(user, session)
    driver = Driver.objects.select_for_update().get(pk=scope.driver_id)
    sponsor = SponsorCompany.objects.select_for_update().get(pk=scope.company_id)
    items = _locked_items(scope)
    token = signing.dumps(_review_payload(driver, sponsor, items), salt='catalog.checkout-review', compress=True)
    return Cart(sponsor=sponsor, point_balance=driver.point_balance_for(sponsor.pk), items=items), token


def purchase_receipt(redemption, *, replayed=False):
    rows = list(redemption.items.order_by('pk'))
    return Purchase(
        items=[row.product_name for row in rows],
        points_spent=redemption.total_points, point_balance=redemption.balance_after,
        redemption_id=redemption.pk, reference=redemption.sale.reference,
        line_items=[{'name': row.product_name, 'unit_points': row.unit_points,
                     'quantity': row.quantity} for row in rows],
        completed_at=redemption.completed_at, replayed=replayed,
    )


@transaction.atomic
def cancel_unfinished_checkout(*, user, key):
    # Recovery belongs to the Driver even if their sponsor access has changed.
    driver = get_object_or_404(Driver.objects.select_for_update(), user=user)
    redemption = Redemption.objects.filter(driver=driver, idempotency_key=key).first()
    if redemption:
        return purchase_receipt(redemption)
    CancelledCheckout.objects.get_or_create(driver=driver, idempotency_key=key)
    return None


def _purchase_reason(names):
    from drivers.services.points import MAX_POINT_REASON_LENGTH

    reason = 'Reward purchase: ' + ', '.join(names)
    if len(reason) > MAX_POINT_REASON_LENGTH:
        reason = reason[: MAX_POINT_REASON_LENGTH - 1] + '…'
    return reason


@transaction.atomic
def checkout_cart(*, user, idempotency_key=None, review_token=None, session=None):
    """Buy everything in the driver's cart: spend the points and empty the cart.

    This is an internal points redemption, not external provider fulfillment.
    """
    # Imported here: drivers.services imports this module to clear carts.
    from drivers.services.points import PointAdjustmentError, spend_driver_points

    scope = driver_catalog_scope(user, session)
    # Serialize checkouts for one Driver before reading their cart. Otherwise
    # concurrent requests can both read the same items and spend twice.
    driver = Driver.objects.select_for_update().get(pk=scope.driver_id)
    if idempotency_key is not None:
        existing = Redemption.objects.filter(driver=driver, idempotency_key=idempotency_key).first()
        if existing:
            return purchase_receipt(existing, replayed=True)
        if CancelledCheckout.objects.filter(driver=driver, idempotency_key=idempotency_key).exists():
            raise CheckoutCancelled()
    sponsor = SponsorCompany.objects.select_for_update().get(pk=scope.company_id)
    items = _locked_items(scope)
    try:
        reviewed = signing.loads(review_token, salt='catalog.checkout-review', max_age=600)
    except (signing.BadSignature, TypeError, ValueError):
        raise ReviewChanged() from None
    if reviewed != _review_payload(driver, sponsor, items):
        raise ReviewChanged()
    if not items:
        raise ValidationError({'detail': 'Your cart is empty.'}, code='cart_empty')
    if any(not item.product.is_available for item in items):
        raise ValidationError(
            {'detail': 'Remove unavailable rewards from your cart before checking out.'},
            code='cart_has_unavailable',
        )

    costs = [point_cost(item.product.price_usd, sponsor.points_per_dollar) for item in items]
    total = sum(costs)
    names = [item.product.name for item in items]
    if total > 0:
        try:
            balance = spend_driver_points(
                driver=driver, sponsor_id=sponsor.pk, point_cost=total,
                reason=_purchase_reason(names),
            ).balance
        except PointAdjustmentError as error:
            raise ValidationError({'detail': error.message}, code=error.code) from error
    else:
        # The ledger rejects zero-point entries, so free rewards leave no row.
        balance = driver.point_balance_for(sponsor.pk)

    completed_at = timezone.now()
    sale = CompletedSale.objects.create(
        sponsor=sponsor,
        driver=driver,
        reference=f'REDEMPTION-{uuid4().hex}',
        gross_amount_usd=sum((item.product.price_usd for item in items), Decimal('0.00')),
        completed_at=completed_at,
    )
    redemption = Redemption.objects.create(
        driver=driver, sponsor=sponsor, sale=sale,
        total_points=total, balance_after=balance, idempotency_key=idempotency_key,
        completed_at=completed_at,
    )
    RedemptionItem.objects.bulk_create([
        RedemptionItem(
            redemption=redemption, product=item.product,
            product_name=item.product.name, unit_price_usd=item.product.price_usd,
            unit_points=cost, quantity=1,
        ) for item, cost in zip(items, costs)
    ])
    CartItem.objects.filter(pk__in=[item.pk for item in items]).delete()
    receipt = purchase_receipt(redemption)
    transaction.on_commit(lambda: notify_reward_purchase(driver, receipt), robust=True)
    return receipt
