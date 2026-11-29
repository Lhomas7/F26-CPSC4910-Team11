from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models
from django.db.models import Sum, Value
from django.db.models.functions import Coalesce

from accounts.fields import EncryptedCharField


def profile_picture_upload_to(instance, filename):
    """Keep user-provided filenames out of storage paths."""
    extension = Path(filename).suffix.lower()
    return f'driver_profiles/{instance.pk}/{uuid4().hex}{extension}'


class Driver(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='driver_profile',
    )
    name = models.CharField(max_length=200)
    profile_picture = models.ImageField(
        upload_to=profile_picture_upload_to,
        blank=True,
        null=True,
        validators=[FileExtensionValidator(['jpg', 'jpeg', 'png', 'webp'])],
    )
    # Store a normalized international number; blank means no contact number.
    # Encrypted at rest (see accounts/fields.py), so it cannot be filtered on in SQL.
    phone_number = EncryptedCharField(blank=True)

    def __str__(self):
        return self.name

    def point_balance_for(self, sponsor_id):
        """One sponsor's balance from the immutable ledger.

        Points from different sponsors never mix, so there is deliberately no
        combined balance.
        """
        return self.point_transactions.filter(sponsor_id=sponsor_id).aggregate(
            balance=Coalesce(Sum('point_change'), Value(0)),
        )['balance']

    def approved_sponsor_ids(self):
        return list(
            self.memberships.filter(status=DriverSponsorMembership.APPROVED).values_list(
                'sponsor_id', flat=True
            )
        )


class DriverSponsorMembership(models.Model):
    """A driver's application to, or membership in, one sponsor organization.

    There is one row per driver and sponsor. Reapplying after a rejection or a
    drop reopens the same row, so a driver never has two active applications
    with one sponsor, and one sponsor's decision never touches another's row.
    """

    PENDING = 'pending'
    APPROVED = 'approved'
    REJECTED = 'rejected'
    DROPPED = 'dropped'
    STATUS_CHOICES = [
        (PENDING, 'Pending'),
        (APPROVED, 'Approved'),
        (REJECTED, 'Rejected'),
        (DROPPED, 'Dropped'),
    ]
    ACTIVE_STATUSES = (PENDING, APPROVED)

    driver = models.ForeignKey(
        Driver,
        on_delete=models.CASCADE,
        related_name='memberships',
    )
    sponsor = models.ForeignKey(
        'accounts.SponsorCompany',
        on_delete=models.PROTECT,
        related_name='driver_memberships',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=PENDING)
    # Details only this sponsor organization keeps about the driver. They are
    # never shown to the driver's other sponsors. Blank means not recorded.
    employee_id = models.CharField(max_length=50, blank=True)
    vehicle = models.CharField(max_length=100, blank=True)
    hire_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('sponsor__name', 'id')
        constraints = [
            models.UniqueConstraint(
                fields=('driver', 'sponsor'),
                name='driver_membership_unique_sponsor',
            ),
        ]
        indexes = [
            models.Index(
                fields=('sponsor', 'status'),
                name='driver_membership_sponsor_idx',
            ),
        ]

    def __str__(self):
        return f'{self.driver} @ {self.sponsor}: {self.status}'

    @property
    def is_active(self):
        return self.status in self.ACTIVE_STATUSES


class ActivePointTransactionManager(models.Manager):
    """Point changes that count: an undone adjustment is kept only for auditing."""

    def get_queryset(self):
        return super().get_queryset().filter(undone_at__isnull=True)


class PointTransaction(models.Model):
    """An auditable, signed change to a driver's point balance.

    A sponsor may undo an adjustment. The row is kept, marked undone, and left
    out of every balance and history through the default manager. Reverse
    relations such as driver.point_transactions use it too. `all_objects`
    includes undone rows for auditing.
    """

    driver = models.ForeignKey(
        Driver,
        on_delete=models.PROTECT,
        related_name='point_transactions',
    )
    sponsor = models.ForeignKey(
        'accounts.SponsorCompany',
        on_delete=models.PROTECT,
        related_name='point_transactions',
    )
    changed_by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name='point_transactions_created',
    )
    point_change = models.IntegerField()
    reason = models.CharField(max_length=500)
    changed_at = models.DateTimeField(auto_now_add=True)
    undone_at = models.DateTimeField(null=True, blank=True)
    undone_by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='point_transactions_undone',
    )

    objects = ActivePointTransactionManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ('-changed_at', '-id')
        # Saves and deletion checks always see undone rows too.
        base_manager_name = 'all_objects'
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(point_change=0),
                name='point_tx_change_nonzero',
            ),
        ]
        indexes = [
            models.Index(
                fields=('driver', '-changed_at'),
                name='point_tx_driver_time_idx',
            ),
            models.Index(
                fields=('sponsor', '-changed_at'),
                name='point_tx_sponsor_time_idx',
            ),
        ]

    def __str__(self):
        sign = '+' if self.point_change > 0 else ''
        return f'{self.driver}: {sign}{self.point_change} points'


class DriverStatusChange(models.Model):
    """Audit record of a change to one of a driver's sponsor memberships."""

    APPLIED = 'applied'
    APPROVED = 'approved'
    REJECTED = 'rejected'
    DROPPED = 'dropped'
    ASSIGNED = 'assigned'
    REMOVED = 'removed'
    ACTION_CHOICES = [
        (APPLIED, 'Applied to sponsor'),
        (APPROVED, 'Approved application'),
        (REJECTED, 'Rejected application'),
        (DROPPED, 'Dropped from sponsor'),
        (ASSIGNED, 'Assigned by administrator'),
        (REMOVED, 'Removed by administrator'),
    ]

    driver = models.ForeignKey(
        Driver,
        on_delete=models.PROTECT,
        related_name='status_changes',
    )
    sponsor = models.ForeignKey(
        'accounts.SponsorCompany',
        on_delete=models.PROTECT,
        related_name='driver_status_changes',
    )
    changed_by_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name='driver_status_changes_made',
    )
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    # Required for rejections and removals; approvals and assignments may be blank.
    reason = models.CharField(max_length=500, blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-changed_at', '-id')

    def __str__(self):
        return f'{self.driver}: {self.get_action_display()}'


class DriverNote(models.Model):
    """An internal note a sponsor organization keeps about one of its drivers.

    Every sponsor user at the organization can read it; the driver and other
    organizations never can.
    """

    MAX_BODY_LENGTH = 2000

    driver = models.ForeignKey(Driver, on_delete=models.CASCADE, related_name='notes')
    sponsor = models.ForeignKey(
        'accounts.SponsorCompany',
        on_delete=models.CASCADE,
        related_name='driver_notes',
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        on_delete=models.SET_NULL,
        related_name='driver_notes_written',
    )
    body = models.TextField(max_length=MAX_BODY_LENGTH)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('-created_at', '-id')
        indexes = [
            models.Index(fields=('sponsor', 'driver', '-created_at'), name='driver_note_lookup_idx'),
        ]

    def __str__(self):
        return f'Note on {self.driver} by {self.sponsor}'


class SponsorBehavior(models.Model):
    """An example behavior a sponsor rewards or penalizes, shown to its drivers."""

    GOOD = 'good'
    BAD = 'bad'
    KIND_CHOICES = [
        (GOOD, 'Earns points'),
        (BAD, 'Costs points'),
    ]
    MAX_PER_KIND = 25
    MAX_DESCRIPTION_LENGTH = 200

    sponsor = models.ForeignKey(
        'accounts.SponsorCompany',
        on_delete=models.CASCADE,
        related_name='behaviors',
    )
    kind = models.CharField(max_length=10, choices=KIND_CHOICES)
    description = models.CharField(max_length=MAX_DESCRIPTION_LENGTH)
    # Always positive; the kind decides whether points are earned or lost.
    point_value = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('kind', '-point_value', 'id')
        constraints = [
            models.UniqueConstraint(
                fields=('sponsor', 'kind', 'description'),
                name='sponsor_behavior_unique_description',
            ),
            models.CheckConstraint(
                condition=models.Q(point_value__gte=1),
                name='sponsor_behavior_points_positive',
            ),
        ]

    def __str__(self):
        return f'{self.sponsor}: {self.description} ({self.signed_points:+})'

    @property
    def signed_points(self):
        return self.point_value if self.kind == self.GOOD else -self.point_value


class RecurringPointRule(models.Model):
    """Points a sponsor awards (or deducts) automatically on a schedule.

    The award_recurring_points management command runs each active rule once
    per period for every APPROVED driver of the sponsor. `last_run_period`
    stores the period key it last ran for (e.g. 2026-11-29, 2026-W48 or
    2026-11), so running the command again in the same period does nothing.
    """

    DAILY = 'daily'
    WEEKLY = 'weekly'
    MONTHLY = 'monthly'
    FREQUENCY_CHOICES = [
        (DAILY, 'Daily'),
        (WEEKLY, 'Weekly'),
        (MONTHLY, 'Monthly'),
    ]
    MAX_PER_SPONSOR = 20

    sponsor = models.ForeignKey(
        'accounts.SponsorCompany',
        on_delete=models.CASCADE,
        related_name='recurring_point_rules',
    )
    points = models.IntegerField()
    reason = models.CharField(max_length=500)
    frequency = models.CharField(max_length=10, choices=FREQUENCY_CHOICES)
    is_active = models.BooleanField(default=True)
    last_run_period = models.CharField(max_length=20, blank=True)
    last_run_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='recurring_point_rules_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('frequency', '-points', 'id')
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(points=0),
                name='recurring_rule_points_nonzero',
            ),
        ]

    def __str__(self):
        return f'{self.sponsor}: {self.points:+} {self.frequency} ({self.reason})'

    def period_key(self, when):
        """The schedule period `when` (a date) falls in, as a sortable string."""
        if self.frequency == self.DAILY:
            return when.isoformat()
        if self.frequency == self.WEEKLY:
            year, week, _ = when.isocalendar()
            return f'{year}-W{week:02d}'
        return f'{when.year}-{when.month:02d}'
