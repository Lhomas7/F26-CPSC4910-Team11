"""Eligibility rules for View-As sessions (administrators and sponsor users)."""

from . import get_account_type, get_mfa_status


def view_as_eligibility(user):
    """Return a safe, public reason when a target cannot use View-As."""
    if get_account_type(user) not in ('driver', 'sponsor'):
        return {
            'code': 'view_as_invalid_role',
            'detail': 'Administrators can only view as a driver or sponsor.',
        }
    if not user.is_active:
        return {
            'code': 'view_as_inactive_target',
            'detail': 'An inactive account cannot be viewed as.',
        }
    mfa = get_mfa_status(user)
    if mfa['required'] and not mfa['enrolled']:
        return {
            'code': 'view_as_target_mfa_required',
            'detail': 'This account must finish setting up multi-factor authentication before it can be viewed as.',
        }
    return None


def sponsor_view_as_eligibility(sponsor_user, driver_user):
    """Why a sponsor user cannot view as this driver, or None when they can.

    Sponsors may only view as drivers with an APPROVED membership in their
    own organization, so a sponsor can never act for another sponsor's driver
    or for an applicant they haven't accepted.
    """
    from drivers.models import DriverSponsorMembership

    if get_account_type(sponsor_user) != 'sponsor' or not sponsor_user.is_active:
        return {
            'code': 'view_as_sponsor_ineligible',
            'detail': 'Only active sponsor users can view as a driver.',
        }
    if driver_user is None or get_account_type(driver_user) != 'driver':
        return {
            'code': 'view_as_invalid_role',
            'detail': 'Sponsors can only view as a driver.',
        }
    approved = DriverSponsorMembership.objects.filter(
        driver__user=driver_user,
        sponsor_id=sponsor_user.sponsor_account.company_id,
        status=DriverSponsorMembership.APPROVED,
    ).exists()
    if not approved:
        return {
            'code': 'view_as_not_your_driver',
            'detail': 'You can only view as approved drivers in your organization.',
        }
    return view_as_eligibility(driver_user)
