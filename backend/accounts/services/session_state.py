from django.conf import settings
from django.utils import timezone

from . import get_account_type
from .device_trust import DEVICE_CHECK_KEY, DEVICE_MODE_KEY

# Epoch seconds, stamped at sign-in and refreshed by SessionTimeoutMiddleware.
AUTH_AT_KEY = 'auth_at'
LAST_ACTIVITY_KEY = 'last_activity'
# When the user signed in before this session began, so the home page can mark
# what is new since their last visit. Django's last_login is already "now".
PREVIOUS_SIGN_IN_KEY = 'previous_sign_in'


def now_ts():
    return timezone.now().timestamp()


def timeout_policy(user, session):
    """The idle/absolute limits that apply to this session, or None.

    When several apply (a sponsor on a shared device), the stricter of each wins.
    """
    applicable = []
    account_type = get_account_type(user)
    if account_type in ('admin', 'sponsor'):
        applicable.append(settings.SESSION_TIMEOUTS[account_type])
    if session.get(DEVICE_MODE_KEY) == 'shared':
        applicable.append(settings.SESSION_TIMEOUTS['shared_device'])
    if not applicable:
        return None

    def strictest(key):
        limits = [policy[key] for policy in applicable if policy.get(key)]
        return min(limits) if limits else None

    return {'idle': strictest('idle'), 'absolute': strictest('absolute')}


def stamp_sign_in(session, previous_sign_in=None):
    timestamp = now_ts()
    session[AUTH_AT_KEY] = timestamp
    session[LAST_ACTIVITY_KEY] = timestamp
    session[PREVIOUS_SIGN_IN_KEY] = previous_sign_in.isoformat() if previous_sign_in else None


def session_info(request):
    """Session details the frontend needs alongside the signed-in user."""
    # Limits follow whoever signed in, even while an admin views as someone else.
    # (real_user is captured before login() runs, so only trust it while
    # impersonation is actually active.)
    user = request.real_user if getattr(request, 'impersonation_active', False) else request.user
    policy = timeout_policy(user, request.session)
    return {
        'device_check': request.session.get(DEVICE_CHECK_KEY),
        'idle_timeout_seconds': policy['idle'] if policy else None,
        # The stored time is the signed-in person's, so it says nothing about a
        # user an administrator is viewing as.
        'previous_sign_in': None
        if getattr(request, 'impersonation_active', False)
        else request.session.get(PREVIOUS_SIGN_IN_KEY),
    }
