from datetime import timedelta

from django.contrib.auth import SESSION_KEY, get_user_model, logout
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from drivers.active_sponsor import SESSION_KEY as ACTIVE_SPONSOR_KEY

from .models import AdminImpersonationEvent
from .services import get_account_type, get_mfa_status
from .services.impersonation import sponsor_view_as_eligibility, view_as_eligibility
from .services.session_state import (
    AUTH_AT_KEY,
    LAST_ACTIVITY_KEY,
    now_ts,
    timeout_policy,
)

IMPERSONATION_TARGET_KEY = 'admin_impersonation_target_id'
IMPERSONATION_STARTED_KEY = 'admin_impersonation_started_at'
IMPERSONATION_ENDED_KEY = 'admin_impersonation_ended'
IMPERSONATION_ROLE_KEY = 'admin_impersonation_target_role'
# Who started the session: 'admin' (the default, for sessions started before
# sponsors could view as drivers) or 'sponsor'.
IMPERSONATOR_ROLE_KEY = 'admin_impersonation_impersonator_role'
# For a sponsor's session, the organization the driver is pinned to.
IMPERSONATION_SPONSOR_KEY = 'admin_impersonation_sponsor_id'
IMPERSONATION_DURATION = timedelta(minutes=30)
SESSION_EXPIRED_MESSAGE = 'Your session expired. Sign in again to continue.'
# Refresh the activity stamp at most this often, so ordinary browsing doesn't
# write the session row on every request.
ACTIVITY_WRITE_INTERVAL = 30


def client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    return forwarded.split(',')[0].strip() if forwarded else request.META.get('REMOTE_ADDR')


def clear_impersonation(session):
    session.pop(IMPERSONATION_TARGET_KEY, None)
    session.pop(IMPERSONATION_STARTED_KEY, None)
    session.pop(IMPERSONATION_ROLE_KEY, None)
    session.pop(IMPERSONATOR_ROLE_KEY, None)
    session.pop(IMPERSONATION_SPONSOR_KEY, None)
    # A sponsor chosen while viewing as a driver belongs to that view only.
    session.pop(ACTIVE_SPONSOR_KEY, None)


def impersonator_role(session):
    return session.get(IMPERSONATOR_ROLE_KEY) or 'admin'


def begin_impersonation(request, target, target_role, *, sponsor_company_id=None):
    """Start a View-As session for the signed-in user and record it.

    A sponsor's session pins the driver's active sponsor to the sponsor's own
    organization, so the sponsor only ever sees and spends that organization's
    catalog and points.
    """
    role = 'sponsor' if sponsor_company_id is not None else 'admin'
    session = request.session
    session[IMPERSONATION_TARGET_KEY] = target.id
    session[IMPERSONATION_ROLE_KEY] = target_role
    session[IMPERSONATION_STARTED_KEY] = timezone.now().isoformat()
    session[IMPERSONATOR_ROLE_KEY] = role
    session.pop(ACTIVE_SPONSOR_KEY, None)
    if sponsor_company_id is not None:
        session[IMPERSONATION_SPONSOR_KEY] = sponsor_company_id
        session[ACTIVE_SPONSOR_KEY] = sponsor_company_id
    else:
        session.pop(IMPERSONATION_SPONSOR_KEY, None)
    AdminImpersonationEvent.objects.create(
        admin=request.user,
        target=target,
        target_role=target_role,
        impersonator_role=role,
        action='start',
        ip_address=client_ip(request),
    )


def end_impersonation(request, reason, action='invalidate', target=None):
    """Record automatic termination before discarding the effective identity."""
    target_id = request.session.get(IMPERSONATION_TARGET_KEY)
    if not target_id:
        return
    if target is None:
        target = get_user_model().objects.filter(pk=target_id).first()
    admin = getattr(request, 'real_user', request.user)
    if not admin.is_authenticated:
        admin = get_user_model().objects.filter(pk=request.session.get(SESSION_KEY)).first()
    # Preserve the role even after a target is deleted or becomes an admin.
    role = request.session.get(IMPERSONATION_ROLE_KEY)
    if role not in ('driver', 'sponsor'):
        start = AdminImpersonationEvent.objects.filter(
            admin=admin,
            target_id=target_id,
            action='start',
        ).first()
        role = start.target_role if start else get_account_type(target) if target else ''
    by_sponsor = impersonator_role(request.session) == 'sponsor'
    AdminImpersonationEvent.objects.create(
        admin=admin,
        target=target,
        target_role=role,
        impersonator_role='sponsor' if by_sponsor else 'admin',
        action=action,
        reason=reason,
        ip_address=client_ip(request),
    )
    clear_impersonation(request.session)
    account = 'sponsor' if by_sponsor else 'administrator'
    request.session[IMPERSONATION_ENDED_KEY] = {
        'active': False,
        'code': reason,
        'impersonator_role': 'sponsor' if by_sponsor else 'admin',
        'detail': f'The View-As session ended. Return to your {account} account.',
    }


def record_view_as_action(request):
    """Audit one successful change an administrator made while viewing as a user."""
    AdminImpersonationEvent.objects.create(
        admin=request.real_user,
        target=request.user,
        target_role=request.session.get(IMPERSONATION_ROLE_KEY) or get_account_type(request.user),
        impersonator_role=impersonator_role(request.session),
        action='action',
        reason=f'{request.method} {request.path}'[:64],
        ip_address=client_ip(request),
    )


def impersonation_details(request, target, admin=None):
    """Return the visible metadata React uses for its persistent warning banner."""
    admin = admin or getattr(request, 'real_user', None)
    started = parse_datetime(request.session.get(IMPERSONATION_STARTED_KEY, ''))
    expires = started + IMPERSONATION_DURATION if started else None
    return {
        'active': True,
        'admin': {
            'id': admin.id,
            'username': admin.get_username(),
            'name': admin.get_full_name() or admin.get_username(),
        },
        'target_role': get_account_type(target),
        'impersonator_role': impersonator_role(request.session),
        'expires_at': expires.isoformat() if expires else None,
    }


class SessionTimeoutMiddleware:
    """Sign out sessions that exceed their idle or absolute limit.

    Runs before AdminImpersonationMiddleware so request.user is still the person
    who signed in: an admin viewing as a driver keeps the admin limits.
    Which limits apply is decided by services.session_state.timeout_policy.
    """

    logout_path = '/api/logout/'

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        policy = timeout_policy(user, request.session) if user.is_authenticated else None
        if policy:
            session = request.session
            now = now_ts()
            # Sessions created before these stamps existed start their clock now.
            if AUTH_AT_KEY not in session:
                session[AUTH_AT_KEY] = now
            if LAST_ACTIVITY_KEY not in session:
                session[LAST_ACTIVITY_KEY] = now
            idle_expired = policy['idle'] and now - session[LAST_ACTIVITY_KEY] >= policy['idle']
            absolute_expired = (
                policy['absolute'] and now - session[AUTH_AT_KEY] >= policy['absolute']
            )
            if idle_expired or absolute_expired:
                end_impersonation(request, 'session_expired', action='expire')
                logout(request)
                # Let logout itself finish normally so the client gets its 204.
                if request.path != self.logout_path:
                    return JsonResponse(
                        {'detail': SESSION_EXPIRED_MESSAGE, 'code': 'session_expired'},
                        status=401,
                    )
            elif now - session[LAST_ACTIVITY_KEY] >= ACTIVITY_WRITE_INTERVAL:
                session[LAST_ACTIVITY_KEY] = now

        return self.get_response(request)


class AdminImpersonationMiddleware:
    """Apply a short-lived, server-validated effective identity to View-As requests.

    Administrators view as drivers and sponsors; sponsor users view as their
    own approved drivers. Either way the session is re-checked on every request
    and ends as soon as the person or the target is no longer eligible.
    """

    blocked_mutation_prefixes = (
        '/api/admin/',
        '/api/profile/',
        '/api/change-password/',
        '/api/password-reset/',
        '/api/mfa/',
        # Reading, clearing, and alert settings belong to the account owner.
        '/api/notifications/',
    )
    # A sponsor acting as a driver also may not apply to, or switch to, other
    # sponsors, nor reach sponsor endpoints with the driver's identity.
    sponsor_blocked_mutation_prefixes = (
        *blocked_mutation_prefixes,
        '/api/driver/sponsors/',
        '/api/sponsor/',
    )
    stop_paths = ('/api/admin/impersonation/stop/', '/api/view-as/stop/')

    def __init__(self, get_response):
        self.get_response = get_response

    @staticmethod
    def impersonator_is_eligible(request):
        """Whether the signed-in person may still hold this View-As session."""
        user = request.real_user
        if not user.is_active:
            return False
        if impersonator_role(request.session) == 'sponsor':
            return (
                get_account_type(user) == 'sponsor'
                and user.sponsor_account.company_id
                == request.session.get(IMPERSONATION_SPONSOR_KEY)
            )
        return user.is_staff

    def __call__(self, request):
        request.real_user = request.user
        audit_write = False
        target_id = request.session.get(IMPERSONATION_TARGET_KEY)
        by_sponsor = impersonator_role(request.session) == 'sponsor'
        if target_id and not request.real_user.is_authenticated:
            end_impersonation(request, 'view_as_admin_session_ended')
            logout(request)
            return JsonResponse(
                {'code': 'session_expired', 'detail': SESSION_EXPIRED_MESSAGE},
                status=401,
            )
        if target_id and request.real_user.is_authenticated:
            admin_mfa = get_mfa_status(request.real_user)
            if not self.impersonator_is_eligible(request):
                end_impersonation(request, 'view_as_admin_ineligible')
                logout(request)
                return JsonResponse(
                    {'code': 'session_expired', 'detail': SESSION_EXPIRED_MESSAGE},
                    status=401,
                )
            if admin_mfa['required'] and not admin_mfa['enrolled']:
                end_impersonation(request, 'view_as_admin_mfa_required')
                target_id = None
        if target_id and request.real_user.is_authenticated:
            try:
                started = parse_datetime(request.session.get(IMPERSONATION_STARTED_KEY, ''))
            except (TypeError, ValueError):
                started = None
            if started and timezone.is_naive(started):
                started = None
            expired = not started or timezone.now() >= started + IMPERSONATION_DURATION
            target = get_user_model().objects.filter(pk=target_id).first()
            if not target:
                ineligible = {'code': 'view_as_target_deleted'}
            elif by_sponsor:
                ineligible = sponsor_view_as_eligibility(request.real_user, target)
            else:
                ineligible = view_as_eligibility(target)

            if expired or ineligible:
                end_impersonation(
                    request,
                    'view_as_expired' if expired else ineligible['code'],
                    action='expire' if expired else 'invalidate',
                    target=target,
                )
            else:
                request.user = target
                request.impersonation_active = True
                if by_sponsor:
                    # Keep the driver on the sponsor's own catalog and points.
                    company_id = request.session[IMPERSONATION_SPONSOR_KEY]
                    if request.session.get(ACTIVE_SPONSOR_KEY) != company_id:
                        request.session[ACTIVE_SPONSOR_KEY] = company_id
                blocked = (
                    self.sponsor_blocked_mutation_prefixes
                    if by_sponsor
                    else self.blocked_mutation_prefixes
                )
                if (
                    request.method not in ('GET', 'HEAD', 'OPTIONS')
                    and request.path not in self.stop_paths
                    and request.path.startswith(blocked)
                ):
                    return JsonResponse(
                        {
                            'detail': 'Stop viewing as this user before changing account, security, or admin settings.'
                        },
                        status=403,
                    )
                # Anything else changed while viewing as this user is allowed,
                # and recorded against the person who is viewing below.
                audit_write = (
                    request.method not in ('GET', 'HEAD', 'OPTIONS')
                    and request.path.startswith('/api/')
                    # Stopping and signing out record their own events.
                    and request.path not in (*self.stop_paths, '/api/logout/')
                )

        # Do not execute a stale target request with the administrator's identity.
        # Keep this guard until the client acknowledges the administrator return;
        # concurrent requests must not silently regain administrator privileges.
        ended = request.session.get(IMPERSONATION_ENDED_KEY)
        if (
            ended
            and request.path.startswith('/api/')
            and request.path
            not in (
                '/api/me/',
                *self.stop_paths,
                '/api/logout/',
                '/api/csrf/',
            )
        ):
            return JsonResponse(ended, status=409)
        response = self.get_response(request)
        if audit_write and response.status_code < 400 and request.user.is_authenticated:
            record_view_as_action(request)
        return response
