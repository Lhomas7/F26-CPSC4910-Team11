import re

from django.contrib.auth import get_user_model
from rest_framework import serializers

from ..input_cleaning import HumanTextField, NameField, NormalizedEmailField, normalize_human_text
from ..models import SponsorCompany

DESCRIPTION_MAX_LENGTH = 1000
PHONE_ERROR = 'Enter a valid phone number, including the country code when outside the US.'


def normalize_contact_phone(value):
    """Return one consistent E.164 number, or '' when none was given."""
    value = (value or '').strip()
    if not value:
        return ''
    # Accept familiar US punctuation, then store one consistent E.164 value.
    compact = re.sub(r'[\s().-]', '', value)
    if compact.isdigit() and len(compact) == 10:
        compact = f'+1{compact}'
    if not re.fullmatch(r'\+[1-9]\d{7,14}', compact):
        raise serializers.ValidationError(PHONE_ERROR)
    return compact


class SponsorOrganizationSerializer(serializers.ModelSerializer):
    """The details of a sponsor organization that its drivers can see.

    Sponsors edit every field here. Drivers only ever read this through their
    own sponsor, and it deliberately leaves out settings such as the catalog
    rate and the driver MFA requirement.
    """

    # Declared here, so uniqueness is checked in validate_name (ignoring case).
    name = HumanTextField(max_length=200)
    description = HumanTextField(
        required=False,
        allow_blank=True,
        max_length=DESCRIPTION_MAX_LENGTH,
        error_messages={
            'max_length': f'Description must be {DESCRIPTION_MAX_LENGTH} characters or fewer.'
        },
    )
    website = serializers.URLField(required=False, allow_blank=True, max_length=200)
    contact_email = NormalizedEmailField(required=False, allow_blank=True, max_length=254)
    contact_phone = serializers.CharField(required=False, allow_blank=True, max_length=40)
    support_contact_name = HumanTextField(required=False, allow_blank=True, max_length=100)
    support_email = NormalizedEmailField(required=False, allow_blank=True, max_length=254)
    support_phone = serializers.CharField(required=False, allow_blank=True, max_length=40)
    support_hours = HumanTextField(required=False, allow_blank=True, max_length=200)

    class Meta:
        model = SponsorCompany
        fields = (
            'id',
            'name',
            'description',
            'website',
            'contact_email',
            'contact_phone',
            'support_contact_name',
            'support_email',
            'support_phone',
            'support_hours',
        )
        read_only_fields = ('id',)

    def validate_name(self, value):
        value = normalize_human_text(value)
        if not value:
            raise serializers.ValidationError('Organization name is required.')
        duplicates = SponsorCompany.objects.filter(name__iexact=value)
        if self.instance is not None:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError('An organization with this name already exists.')
        return value

    def validate_website(self, value):
        value = value.strip()
        # URLField also accepts ftp:// links; a public website must be http(s).
        if value and not re.match(r'^https?://', value, re.IGNORECASE):
            raise serializers.ValidationError(
                'Enter a website address starting with http:// or https://.'
            )
        return value

    def validate_contact_phone(self, value):
        return normalize_contact_phone(value)

    def validate_support_phone(self, value):
        return normalize_contact_phone(value)


class SponsorPricingSerializer(serializers.ModelSerializer):
    """The organization's point exchange rate, which only its sponsors see and change."""

    points_per_dollar = serializers.IntegerField(
        min_value=1,
        max_value=100000,
        error_messages={
            'min_value': 'Enter a whole number from 1 to 100,000 points per dollar.',
            'max_value': 'Enter a whole number from 1 to 100,000 points per dollar.',
            'invalid': 'Enter a whole number from 1 to 100,000 points per dollar.',
        },
    )

    class Meta:
        model = SponsorCompany
        fields = ('points_per_dollar',)


_LIMIT_MESSAGE = 'Enter a whole number from 1 to 1,000,000 points, or leave it blank for no limit.'


def _limit_field():
    return serializers.IntegerField(
        min_value=1,
        max_value=1_000_000,
        allow_null=True,
        required=False,
        error_messages={
            'min_value': _LIMIT_MESSAGE,
            'max_value': _LIMIT_MESSAGE,
            'invalid': _LIMIT_MESSAGE,
        },
    )


class SponsorPointLimitsSerializer(serializers.ModelSerializer):
    """The smallest and largest point change a sponsor may make in one transaction.

    Blank (null) means no organization limit; the system-wide cap still applies.
    """

    min_points_per_transaction = _limit_field()
    max_points_per_transaction = _limit_field()

    class Meta:
        model = SponsorCompany
        fields = ('min_points_per_transaction', 'max_points_per_transaction')

    def validate(self, attrs):
        def current(field):
            return attrs.get(field, getattr(self.instance, field, None))

        minimum = current('min_points_per_transaction')
        maximum = current('max_points_per_transaction')
        if minimum is not None and maximum is not None and minimum > maximum:
            raise serializers.ValidationError(
                {'max_points_per_transaction': 'The maximum must be at least the minimum.'}
            )
        return attrs


class AdminSponsorOrganizationSerializer(SponsorOrganizationSerializer):
    """Everything an administrator manages about an organization, in one place.

    Reuses the sponsor-facing validation for the public details, catalog rate
    and point limits, and adds whether the organization is active.
    """

    points_per_dollar = serializers.IntegerField(
        min_value=1,
        max_value=100000,
        required=False,
        error_messages=SponsorPricingSerializer._declared_fields[
            'points_per_dollar'
        ].error_messages,
    )
    min_points_per_transaction = _limit_field()
    max_points_per_transaction = _limit_field()
    is_active = serializers.BooleanField(required=False)
    sponsor_count = serializers.IntegerField(read_only=True)
    driver_count = serializers.IntegerField(read_only=True)

    class Meta(SponsorOrganizationSerializer.Meta):
        fields = (
            *SponsorOrganizationSerializer.Meta.fields,
            'points_per_dollar',
            'min_points_per_transaction',
            'max_points_per_transaction',
            'driver_mfa_required',
            'is_active',
            'sponsor_count',
            'driver_count',
            'created_at',
        )
        read_only_fields = ('id', 'sponsor_count', 'driver_count', 'created_at')

    def validate(self, attrs):
        attrs = super().validate(attrs)
        return SponsorPointLimitsSerializer(instance=self.instance).validate(attrs)


class SponsorTeamMemberSerializer(serializers.ModelSerializer):
    """A sponsor user at the signed-in sponsor's company, for team management."""

    name = serializers.SerializerMethodField()
    is_self = serializers.SerializerMethodField()

    class Meta:
        model = get_user_model()
        fields = (
            'id',
            'name',
            'first_name',
            'last_name',
            'username',
            'email',
            'is_active',
            'is_self',
        )
        read_only_fields = fields

    def get_name(self, user):
        return user.get_full_name() or user.get_username()

    def get_is_self(self, user):
        request = self.context.get('request')
        return bool(request and request.user.pk == user.pk)


class SponsorTeamMemberStatusSerializer(serializers.Serializer):
    """Changes one teammate: their name, email, or whether the account is on.

    Every field is optional. Turning an account off or on, and changing an
    email (which controls password resets), need the sponsor's password.
    """

    is_active = serializers.BooleanField(required=False)
    first_name = NameField(required=False)
    last_name = NameField(required=False)
    email = NormalizedEmailField(max_length=254, required=False)
    current_password = serializers.CharField(
        write_only=True, required=False, allow_blank=True, trim_whitespace=False
    )

    def validate(self, attrs):
        if not set(attrs) - {'current_password'}:
            raise serializers.ValidationError('Choose something to change.')
        return attrs


class SponsorTeamMemberCreateSerializer(serializers.Serializer):
    """A new sponsor user for the signed-in sponsor's company."""

    first_name = NameField()
    last_name = NameField()
    email = NormalizedEmailField(max_length=254)
    current_password = serializers.CharField(
        write_only=True, required=False, allow_blank=True, trim_whitespace=False
    )
