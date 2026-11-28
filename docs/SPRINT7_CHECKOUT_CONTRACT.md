# Sprint 7 checkout review and recovery contract

## Review

`POST /api/cart/review/` accepts `{}` and returns the existing cart shape plus
`review_token`. Show the returned items, point costs, total, and balance before
confirmation. The signed token expires after ten minutes and binds the Driver,
Sponsor, conversion rate, balance, cart-row/product identities, names, USD
prices, and listing availability. The client must not modify or construct it.

## Checkout

`POST /api/cart/checkout/` accepts `idempotency_key` (UUID) and `review_token`.
The key remains optional for compatibility, but the new UI must create one at
confirmation and preserve it for recovery. A new checkout requires a valid
review. An already completed key returns its original receipt before token
validation, including when no token is supplied on the retry.

Missing, expired, tampered, or changed reviews return 409:

```json
{"code":"review_changed","detail":"Your cart or pricing changed. Review it again before purchasing.","review":{"results":[],"review_token":"..."}}
```

The actual `review` contains the full current cart response. Present it for
another explicit confirmation. Do not automatically resubmit against a fresh
token. The service locks the Driver, Sponsor conversion rate, cart rows, and
products while validating and recording a purchase.

Successful checkout retains the existing `purchase.items` list of names and
adds/returns `redemption_id`, `reference`, `points_spent`, `point_balance` (balance
after that purchase), `replayed`, `completed_at`, and `line_items`:

```json
[{"name":"Travel Mug","unit_points":1250,"quantity":1}]
```

These item values come from redemption snapshots, not today's catalog. No USD
prices are exposed by the itemized receipt. Quantity is currently always one.

## Recover an exact attempt

`GET /api/cart/redemptions/by-key/<uuid>/` returns `{"purchase": ...}` using the
same receipt shape. It performs no write and is scoped to the effective Driver.
The owner can recover a historical receipt even after losing Sponsor membership.
Other Drivers receive 404. This is not a most-recent-purchase lookup.

A 404 means no completed matching redemption was found at read time. Keep the
attempt pending. A checkout retry may complete the original purchase and must
use the same key.

`POST /api/cart/checkout/<uuid>/cancel/` accepts an empty body. It returns
`{"status": "completed", "purchase": ...}` if checkout already committed, or
`{"status": "cancelled"}` after recording a cancellation for the Driver and key.
The operation is idempotent and available to the owning active Driver after a
sponsor change. An administrator viewing as the Driver can use both, and each is
audited (see ACCOUNT_SECURITY.md). Both operations lock the same Driver row,
so a checkout that arrives after cancellation returns `409 checkout_cancelled`.

## Errors

Cart validation responses now include `code`. Checkout domain errors use
`cart_empty`, `cart_has_unavailable`, or `insufficient_points`; serializer/input
errors use `invalid_request`. Permission errors retain their existing codes.
Lookup 404 responses use `not_found`. Network/server failures or an unusable
success body remain uncertain outcomes. Never infer their outcome from an
English error message or from a failed later retry.

## Integration status

Group 7 connects the cart frontend to review tokens, itemized receipts, exact-key
lookup, and recovery. A pending key and original organization are stored per
Driver in sessionStorage; review tokens stay in memory. Closing the drawer
retains its pending attempt or latest receipt. Uncertain outcomes block further
cart changes; a retry never silently adopts a new review. The original token
can authorize a retry only while held in memory and within its ten-minute window.
Apply `catalog.0006_cancelled_checkout` before using cancellation. SQLite tests
cover review drift, token rejection, replay, snapshot lookup, cancellation, and
ownership. Live MySQL locking
behavior and full browser checkout remain final integration checks. External
provider synchronization is integrated; checkout reviews the saved catalog data,
not a fresh external-provider request. A provider refresh between review and
confirmation invalidates the old review and requires explicit reconfirmation.
