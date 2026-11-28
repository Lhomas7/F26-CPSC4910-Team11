from django.utils import timezone
from rest_framework import serializers

from accounts.input_cleaning import HumanTextField
from accounts.models import SponsorDriverAlert
from accounts.serializers.sponsor_organization import normalize_contact_phone
from accounts.serializers.registration import SponsorIdsField

from .models import (
    Driver,
    DriverSponsorMembership,
    DriverStatusChange,
    PointTransaction,
    SponsorBehavior,
)
from .services import MAX_POINT_ADJUSTMENT, MAX_POINT_REASON_LENGTH, can_undo, is_purchase
from .services.reasons import MAX_REASON_LENGTH, normalize_reason


class DriverSerializer(serializers.ModelSerializer):
    """A driver as one sponsor sees them: only that sponsor's status and points.

    The sponsor comes from the context, and the view annotates the driver with
    that membership's status and balance.
    """

    username = serializers.CharField(source='user.username', read_only=True)
    # Contact details so the driver's own sponsors can reach them.
    email = serializers.EmailField(source='user.email', read_only=True)
    sponsor = serializers.SerializerMethodField()
    sponsor_name = serializers.SerializerMethodField()
    status = serializers.CharField(source='membership_status', read_only=True)
    point_balance = serializers.IntegerField(source='calculated_point_balance', read_only=True)
    # This organization's own details about the driver, from its membership.
    employee_id = serializers.CharField(source='membership_employee_id', read_only=True)
    vehicle = serializers.CharField(source='membership_vehicle', read_only=True)
    hire_date = serializers.DateField(source='membership_hire_date', read_only=True)

    class Meta:
        model = Driver
        fields = [
            'id',
            'user',
            'username',
            'name',
            'email',
            'phone_number',
            'sponsor',
            'sponsor_name',
            'status',
            'point_balance',
            'employee_id',
            'vehicle',
            'hire_date',
        ]
        read_only_fields = fields

    def get_sponsor(self, driver):
        return self.context['sponsor'].pk

    def get_sponsor_name(self, driver):
        return self.context['sponsor'].name


class SponsorDriverProfileSerializer(serializers.Serializer):
    """What a sponsor may change about one of their drivers.

    Name and phone belong to the driver and every sponsor sees them. The other
    fields live on this organization's membership and only it sees them.
    """

    name = HumanTextField(required=False, max_length=200)
    phone_number = serializers.CharField(required=False, allow_blank=True, max_length=30)
    employee_id = HumanTextField(required=False, allow_blank=True, max_length=50)
    vehicle = HumanTextField(required=False, allow_blank=True, max_length=100)
    hire_date = serializers.DateField(required=False, allow_null=True)

    DRIVER_FIELDS = ('name', 'phone_number')
    MEMBERSHIP_FIELDS = ('employee_id', 'vehicle', 'hire_date')

    def validate_name(self, value):
        if not value:
            raise serializers.ValidationError('Name is required.')
        return value

    def validate_phone_number(self, value):
        return normalize_contact_phone(value)

    def validate_hire_date(self, value):
        if value is not None and value > timezone.localdate():
            raise serializers.ValidationError('Hire date cannot be in the future.')
        return value

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError('Change at least one detail.')
        return attrs

    def save(self, *, driver, membership):
        data = self.validated_data
        driver_fields = [field for field in self.DRIVER_FIELDS if field in data]
        membership_fields = [field for field in self.MEMBERSHIP_FIELDS if field in data]
        for field in driver_fields:
            setattr(driver, field, data[field])
        for field in membership_fields:
            setattr(membership, field, data[field])
        if driver_fields:
            driver.save(update_fields=driver_fields)
        if membership_fields:
            membership.save(update_fields=[*membership_fields, 'updated_at'])
        return driver


class DriverMembershipSerializer(serializers.ModelSerializer):
    """One of the driver's own sponsors. Only an approved membership has a balance."""

    sponsor = serializers.SerializerMethodField()

    class Meta:
        model = DriverSponsorMembership
        fields = ['sponsor', 'status']
        read_only_fields = fields

    def get_sponsor(self, membership):
        return {'id': membership.sponsor_id, 'name': membership.sponsor.name}

    def to_representation(self, membership):
        data = super().to_representation(membership)
        if membership.status == DriverSponsorMembership.APPROVED:
            data['point_balance'] = membership.point_balance
        return data


class DriverSponsorApplySerializer(serializers.Serializer):
    sponsor_ids = SponsorIdsField(required=True, allow_empty=False)


class ActiveSponsorSerializer(serializers.Serializer):
    sponsor_id = serializers.IntegerField(min_value=1)


class PointAdjustmentRequestSerializer(serializers.Serializer):
    point_change = serializers.IntegerField()
    reason = serializers.CharField(
        required=False,
        allow_blank=True,
        trim_whitespace=False,
        max_length=MAX_POINT_REASON_LENGTH + 1,
    )


class PointTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PointTransaction
        fields = (
            'id',
            'driver',
            'sponsor',
            'changed_by_user',
            'point_change',
            'reason',
            'changed_at',
        )
        read_only_fields = fields


def _display_name(user):
    if user is None:
        return None
    return user.get_full_name() or user.username


class PointHistorySerializer(serializers.ModelSerializer):
    """One point change as shown in point history, with readable names."""

    driver_name = serializers.CharField(source='driver.name', read_only=True)
    sponsor_name = serializers.CharField(source='sponsor.name', read_only=True)
    changed_by_name = serializers.SerializerMethodField()
    can_undo = serializers.SerializerMethodField()
    is_purchase = serializers.SerializerMethodField()

    class Meta:
        model = PointTransaction
        fields = (
            'id',
            'driver',
            'driver_name',
            'sponsor_name',
            'point_change',
            'reason',
            'changed_by_name',
            'changed_at',
            'can_undo',
            'is_purchase',
        )
        read_only_fields = fields

    def get_changed_by_name(self, transaction):
        return _display_name(transaction.changed_by_user)

    def get_can_undo(self, transaction):
        # Only the sponsor organization that made an adjustment may undo it.
        return bool(self.context.get('sponsor_view')) and can_undo(transaction)

    def get_is_purchase(self, transaction):
        return is_purchase(transaction)


class DriverRemovalRequestSerializer(serializers.Serializer):
    # The service enforces the real rules; this only bounds the payload size.
    reason = serializers.CharField(
        required=False,
        allow_blank=True,
        trim_whitespace=False,
        max_length=MAX_REASON_LENGTH + 1,
    )


class DriverStatusChangeSerializer(serializers.ModelSerializer):
    class Meta:
        model = DriverStatusChange
        fields = ('id', 'driver', 'sponsor', 'action', 'reason', 'changed_at')
        read_only_fields = fields


class SponsorDriverAlertSerializer(serializers.ModelSerializer):
    """The signed-in sponsor's point alert choices for one driver."""

    class Meta:
        model = SponsorDriverAlert
        fields = ('on_points_added', 'on_points_removed')


class SponsorBehaviorSerializer(serializers.ModelSerializer):
    """A sponsor's example behavior; the sponsor comes from the request."""

    point_value = serializers.IntegerField(min_value=1, max_value=MAX_POINT_ADJUSTMENT)
    signed_points = serializers.IntegerField(read_only=True)
    # Bounds the payload only; validate_description applies the real limit.
    description = serializers.CharField(trim_whitespace=False, max_length=MAX_REASON_LENGTH + 1)

    class Meta:
        model = SponsorBehavior
        fields = ('id', 'kind', 'description', 'point_value', 'signed_points')
        read_only_fields = ('id', 'signed_points')
        # Uniqueness is checked in validate() with a friendlier message.
        validators = []

    def validate_description(self, value):
        def error(code, message):
            if code == 'missing_reason':
                message = 'Describe this behavior.'
            return serializers.ValidationError(message, code=code)

        description = normalize_reason(value, subject='this behavior', error=error)
        limit = SponsorBehavior.MAX_DESCRIPTION_LENGTH
        if len(description) > limit:
            raise serializers.ValidationError(
                f'Behaviors must be {limit} characters or fewer.', code='description_too_long'
            )
        return description

    def validate(self, attrs):
        sponsor = self.context['sponsor']
        kind = attrs.get('kind', getattr(self.instance, 'kind', None))
        description = attrs.get('description', getattr(self.instance, 'description', None))
        siblings = SponsorBehavior.objects.filter(sponsor=sponsor, kind=kind)
        if self.instance is not None:
            siblings = siblings.exclude(pk=self.instance.pk)
        if siblings.filter(description__iexact=description).exists():
            raise serializers.ValidationError(
                {'description': 'This behavior is already listed.'}, code='duplicate_behavior'
            )
        if siblings.count() >= SponsorBehavior.MAX_PER_KIND:
            raise serializers.ValidationError(
                {'kind': f'You can list up to {SponsorBehavior.MAX_PER_KIND} behaviors of each kind.'},
                code='too_many_behaviors',
            )
        return attrs
