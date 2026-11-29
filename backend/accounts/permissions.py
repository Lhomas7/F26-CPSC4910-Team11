from rest_framework.permissions import BasePermission

from .services import get_account_type, get_mfa_status

ORGANIZATION_INACTIVE_MESSAGE = (
    'Your organization is not active in the Good Driver program. Contact the program administrator.'
)


class MFAEnrolled(BasePermission):
    """Blocks privileged actions until a required MFA method is enrolled.

    A leaked password alone must not be enough to reach privileged admin or
    sponsor endpoints; this is the server-side half of the MFA requirement
    (the frontend also walls off the UI, but that alone is not enforcement).
    """

    message = 'Multi-factor authentication must be set up before continuing.'

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        status = get_mfa_status(user)
        return (not status['required']) or status['enrolled']


class AdminAccount(BasePermission):
    """Limits an endpoint to admin accounts."""

    message = 'Only admin accounts can do this.'

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and get_account_type(user) == 'admin')


class SponsorOrAdmin(BasePermission):
    """Limits an endpoint to sponsor and admin accounts."""

    message = 'Only sponsor and admin accounts can do this.'

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        return get_account_type(user) in ('sponsor', 'admin')


class SponsorAccount(BasePermission):
    """Limits an endpoint to sponsor accounts.

    Uses the resolved account type rather than the mere presence of a
    sponsor_account relation, so a staff user who also has one is still
    treated as an admin and refused.
    """

    message = 'Only sponsor accounts can do this.'

    def has_permission(self, request, view):
        user = request.user
        if not (user and user.is_authenticated and get_account_type(user) == 'sponsor'):
            return False
        if not user.sponsor_account.company.is_active:
            # Covers sessions that were already signed in when it was deactivated.
            self.message = ORGANIZATION_INACTIVE_MESSAGE
            return False
        return True


class DriverAccount(BasePermission):
    """Limits an endpoint to driver accounts."""

    message = 'Only driver accounts can do this.'

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and get_account_type(user) == 'driver')


class DriverOrSponsor(BasePermission):
    """Limits an endpoint to driver and sponsor accounts."""

    message = 'Only driver and sponsor accounts can do this.'

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        return get_account_type(user) in ('driver', 'sponsor')
