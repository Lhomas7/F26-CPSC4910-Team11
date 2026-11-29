"""Run recurring point rules: the automated half of point management.

Each active RecurringPointRule awards its points to every APPROVED driver of
its sponsor once per period (day, ISO week, or month). The rule row is locked
while it runs and stamped with the period, so overlapping or repeated runs in
the same period never award twice.
"""

import logging
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from drivers.models import DriverSponsorMembership, RecurringPointRule

from .points import PointAdjustmentError, award_automated_points

logger = logging.getLogger(__name__)


@dataclass
class RuleRun:
    rule_id: int
    sponsor: str
    period: str
    skipped: bool = False
    awarded: int = 0
    failures: list = field(default_factory=list)


def run_recurring_rules(today=None):
    """Run every due rule for `today` (defaults to the current date). Returns RuleRuns."""
    today = today or timezone.localdate()
    results = []
    rule_ids = RecurringPointRule.objects.filter(is_active=True).values_list('pk', flat=True)
    for rule_id in list(rule_ids):
        results.append(_run_rule(rule_id, today))
    return results


@transaction.atomic
def _run_rule(rule_id, today):
    rule = RecurringPointRule.objects.select_for_update().select_related('sponsor').get(pk=rule_id)
    period = rule.period_key(today)
    result = RuleRun(rule.pk, rule.sponsor.name, period)
    if not rule.is_active or rule.last_run_period == period:
        result.skipped = True
        return result

    memberships = DriverSponsorMembership.objects.filter(
        sponsor=rule.sponsor, status=DriverSponsorMembership.APPROVED
    ).select_related('driver')
    for membership in memberships:
        try:
            # A savepoint per driver, so one refusal (say, too few points for
            # a deduction) never undoes the other drivers' awards.
            with transaction.atomic():
                award_automated_points(
                    driver=membership.driver,
                    sponsor_id=rule.sponsor_id,
                    point_change=rule.points,
                    reason=rule.reason,
                )
            result.awarded += 1
        except PointAdjustmentError as error:
            result.failures.append((membership.driver.name, error.message))
            logger.info(
                'Recurring rule %s skipped driver %s: %s', rule.pk, membership.driver_id, error.code
            )

    rule.last_run_period = period
    rule.last_run_at = timezone.now()
    rule.save(update_fields=['last_run_period', 'last_run_at'])
    return result
