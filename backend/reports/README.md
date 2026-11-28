# Administrator sales reports

The `reports` app stores immutable completed-sale facts and exposes
Administrator-only sales summaries.

## Data contract

`CompletedSale` snapshots the Sponsor, Driver, gross USD amount, completion
time, and the project's one-percent share. The share is stored to four decimal
places so it remains exactly one percent of a two-decimal sale instead of being
rounded to cents per transaction. Historical reports never recalculate money
from mutable catalog prices, point conversion rates, or a Driver's current
Sponsor relationship.

The catalog checkout service now creates one `CompletedSale` in the same atomic
transaction as point spending, redemption snapshots, and cart deletion. A failed
report write rolls back the entire checkout. Replaying a completed request key
does not create another sale. Local demo seeding and Django admin can also
provide development records. No external store order or fulfillment is implied.

## API

- `GET /api/reports/sales/options/` lists Sponsor choices and every Driver. Add
  `sponsor_id` to list only the Drivers who belong to or bought from one Sponsor.
- `GET /api/reports/sales/` requires `group_by=sponsor` or `group_by=driver`.
  Optional `sponsor_id` narrows either report. Optional `driver_id` is accepted
  only for a Driver report. On its own it covers that Driver's sales with every
  Sponsor (one row per Sponsor); with `sponsor_id` the Driver must belong to or
  have bought from that Sponsor.
- `view=summary` (the default) returns one row per Sponsor or Driver;
  `view=detail` returns one row per sale with its date, reference, Sponsor,
  Driver, gross amount, and project share.
- Optional `start_date` and `end_date` (`YYYY-MM-DD`, inclusive, compared with
  the sale's completion date in UTC) limit both views and their totals.
- `GET /api/reports/sales/export/` takes the same filters plus `file_format`
  (`csv`, `csv-utf8`, `xlsx`, `pdf`, or `html`) and exports either view.

- `GET /api/reports/invoices/?sponsor_id=` builds one Sponsor's invoice:
  every completed sale, grouped by Driver, with each purchased item's name, unit
  price, quantity, and line total, plus a subtotal and fee per Driver and an
  invoice total. A Driver's fee (`fee_usd`) is the sum of the one-percent
  `project_share_usd` stored on their sales, kept to four decimal places like
  the sales report; `fee_rate_percent` gives the rate. `total_fee_usd` is the
  total fee due, the sum of every Driver's fee, which equals the sales report's
  project share for the same Sponsor and period. Every export opens with a
  summary of total sales, fee rate, and total fee due. Optional `start_date` and `end_date` set the billing period (same rules
  as above). Prices come from the `RedemptionItem` snapshot taken at checkout,
  and subtotals are the recorded sale amounts. A sale with no item snapshot
  (such as local demo data) is listed as one unitemized line.
- `GET /api/reports/invoices/export/` takes the same filters plus `file_format`
  (`csv`, `pdf`, or `html`).

All of these endpoints require an active Administrator with enrolled MFA. The report
returns paginated rows plus totals across the full filtered scope.

## Focused tests

```powershell
cd backend
$env:DB_ENGINE = "sqlite"
$env:DJANGO_DEBUG = "true"
python manage.py test reports.tests accounts.tests.test_seed_local_demo
```

