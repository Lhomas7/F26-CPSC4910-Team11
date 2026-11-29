import hashlib
import logging
from datetime import timedelta

import pyotp
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.core.cache import cache
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..input_cleaning import PASSWORD_SPECIAL_CHARACTERS, password_requirements
from ..middleware import (
    IMPERSONATION_ENDED_KEY,
    client_ip,
    impersonation_details,
    impersonator_role,
)
from ..models import AdminImpersonationEvent, PasswordChangeEvent
from ..permissions import ORGANIZATION_INACTIVE_MESSAGE
from ..sensitive import hide_sensitive_data
from ..serializers import (
    ChangePasswordSerializer,
    DeviceCheckSerializer,
    LoginMFARequestCodeSerializer,
    LoginMFASerializer,
    LoginSerializer,
    PasswordResetRequestSerializer,
)
from ..services import get_account_type, get_mfa_status, get_public_user
from ..services.crypto import decrypt_secret
from ..services.delivery import send_email_code, send_sms_code
from ..services.device_trust import (
    DEVICE_CHECK_KEY,
    DEVICE_MODE_KEY,
    device_check_reason,
    revoke_devices,
    trust_device,
)
from ..services.login_audit import record_login_attempt
from ..services.login_throttle import locked_out_response, lockout_seconds_remaining
from ..services.mfa import create_mfa_code, verify_backup_code, verify_code
from ..services.notify import notify_password_reset, notify_unrecognized_sign_in
from ..services.password_audit import mark_password_change
from ..services.password_reset import (
    find_resettable_users,
    send_password_reset_emails_in_background,
    token_is_valid,
    user_from_uid,
)
from ..services.reauth import current_password_error
from ..services.session_state import session_info, stamp_sign_in

logger = logging.getLogger(__name__)


class AnonymousAPIView(APIView):
    authentication_classes = ()
    permission_classes = ()


def complete_login(request, user):
    """Sign the user in and decide whether to ask "Is this your device?".

    Shared by the password and MFA steps. The device check runs before this
    success is recorded so the failures that preceded it are still counted.
    """
    reason = device_check_reason(request, user)
    # login() overwrites last_login, so keep the previous visit first.
    previous_sign_in = user.last_login
    login(request, user)
    record_login_attempt(user.get_username(), successful=True, user=user)
    stamp_sign_in(request.session, previous_sign_in)
    if reason:
        request.session[DEVICE_CHECK_KEY] = reason
    else:
        request.session[DEVICE_MODE_KEY] = 'trusted'
    return Response({**get_public_user(user), 'session': session_info(request)})


@hide_sensitive_data
class LoginView(AnonymousAPIView):
    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        username = serializer.validated_data['username'].strip()
        password = serializer.validated_data['password']

        # Checked before the password is, so a locked username cannot be guessed
        # at, and an unknown username is refused exactly like a real one.
        locked_for = lockout_seconds_remaining(username)
        if locked_for:
            return locked_out_response(locked_for)

        user = authenticate(request, username=username, password=password)
        if user is None or get_account_type(user) is None:
            # authenticate() returns None for a wrong password too, so resolve
            # the targeted account separately to link the failure to it.
            targeted = get_user_model().objects.filter(username__iexact=username).first()
            record_login_attempt(username, successful=False, user=targeted)
            return Response(
                {'detail': 'Invalid username or password.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if get_account_type(user) == 'sponsor' and not user.sponsor_account.company.is_active:
            # Checked after the password, so this never reveals which
            # organization an unknown username belongs to.
            record_login_attempt(username, successful=False, user=user)
            return Response(
                {'detail': ORGANIZATION_INACTIVE_MESSAGE, 'code': 'organization_inactive'},
                status=status.HTTP_403_FORBIDDEN,
            )

        mfa = getattr(user, 'mfa_settings', None)
        if mfa is not None and mfa.any_enabled:
            # Stage a pending-MFA session. No authenticated session exists yet.
            # Codes are NOT sent here: the user picks their method on the second
            # step, then POST /login/mfa/request-code/ delivers a code for that
            # method only.
            request.session['pending_mfa_user_id'] = user.id
            request.session['pending_mfa_expires'] = (
                timezone.now() + timedelta(minutes=5)
            ).isoformat()
            request.session['pending_mfa_attempts'] = 0
            request.session.set_expiry(300)

            # The password step alone is not a completed sign-in; the outcome is
            # recorded when the second factor succeeds or fails.
            return Response({'mfa': get_mfa_status(user)})

        return complete_login(request, user)


@hide_sensitive_data
class LoginMFAView(AnonymousAPIView):
    def post(self, request):
        serializer = LoginMFASerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        method = serializer.validated_data['method']
        code = serializer.validated_data['code']

        pending_user_id = request.session.get('pending_mfa_user_id')
        pending_expires_str = request.session.get('pending_mfa_expires')
        pending_attempts = request.session.get('pending_mfa_attempts', 0)

        if pending_user_id is None:
            return Response(
                {'detail': 'Session expired, log in again.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        pending_expires = parse_datetime(pending_expires_str)
        if pending_expires is None or timezone.now() > pending_expires:
            self._clear_pending_mfa(request)
            return Response(
                {'detail': 'Session expired, log in again.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if pending_attempts >= 5:
            self._clear_pending_mfa(request)
            return Response(
                {'detail': 'Too many attempts, log in again.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        try:
            user = get_user_model().objects.get(id=pending_user_id)
        except get_user_model().DoesNotExist:
            self._clear_pending_mfa(request)
            return Response(
                {'detail': 'Session expired, log in again.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        locked_for = lockout_seconds_remaining(user.get_username())
        if locked_for:
            self._clear_pending_mfa(request)
            return locked_out_response(locked_for)

        verified = False
        if method == 'totp':
            mfa = getattr(user, 'mfa_settings', None)
            if mfa is not None and mfa.totp_enabled and mfa.totp_secret_encrypted:
                secret = decrypt_secret(mfa.totp_secret_encrypted)
                verified = pyotp.TOTP(secret).verify(code)
        elif method == 'backup':
            verified = verify_backup_code(user, code)
        else:
            verified = verify_code(user, purpose='login', method=method, raw_code=code)

        if not verified:
            request.session['pending_mfa_attempts'] = pending_attempts + 1
            record_login_attempt(user.get_username(), successful=False, user=user)
            return Response(
                {'detail': 'Invalid code.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        self._clear_pending_mfa(request)
        return complete_login(request, user)

    def _clear_pending_mfa(self, request):
        for key in ('pending_mfa_user_id', 'pending_mfa_expires', 'pending_mfa_attempts'):
            request.session.pop(key, None)
        request.session.set_expiry(0)


@hide_sensitive_data
class LoginMFARequestCodeView(AnonymousAPIView):
    """Send a login-purpose code for a single method during the staged MFA step.

    Anonymous like /login/mfa/ because no authenticated session exists yet; the
    pending session (set by POST /login/) identifies the user.
    """

    def post(self, request):
        pending_user_id = request.session.get('pending_mfa_user_id')
        if pending_user_id is None:
            return Response(
                {'detail': 'Session expired, log in again.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        pending_expires = parse_datetime(request.session.get('pending_mfa_expires'))
        if pending_expires is None or timezone.now() > pending_expires:
            return Response(
                {'detail': 'Session expired, log in again.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            user = get_user_model().objects.get(id=pending_user_id)
        except get_user_model().DoesNotExist:
            return Response(
                {'detail': 'Session expired, log in again.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        locked_for = lockout_seconds_remaining(user.get_username())
        if locked_for:
            return locked_out_response(locked_for)

        serializer = LoginMFARequestCodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        method = serializer.validated_data['method']

        mfa = getattr(user, 'mfa_settings', None)
        if mfa is None or not getattr(mfa, f'{method}_enabled', False):
            return Response(
                {'detail': f'{method.title()} is not enabled for this account.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if method == 'sms' and not mfa.phone_number:
            return Response(
                {'detail': 'No phone number on file.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        throttle_key = f'mfa_resend:{user.id}'
        if not cache.add(throttle_key, '1', 30):
            return Response(
                {'detail': 'Please wait before requesting a new code.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        raw_code = create_mfa_code(user, purpose='login', method=method)
        if method == 'email':
            send_email_code(user, raw_code)
        else:
            send_sms_code(mfa.phone_number or '', raw_code)
        return Response({'detail': 'Verification code sent.'})


@method_decorator(never_cache, name='dispatch')
class MeView(APIView):
    permission_classes = ()

    def get(self, request):
        user = request.user
        if not user.is_authenticated:
            return Response({'authenticated': False})
        public_user = get_public_user(user)
        if public_user is None:
            return Response({'authenticated': False})
        if getattr(request, 'impersonation_active', False):
            public_user['impersonation'] = impersonation_details(request, user)
        elif request.session.get(IMPERSONATION_ENDED_KEY):
            public_user['impersonation'] = request.session[IMPERSONATION_ENDED_KEY]
        public_user['session'] = session_info(request)
        return Response({'authenticated': True, 'user': public_user})


@method_decorator(never_cache, name='dispatch')
class DeviceCheckView(APIView):
    """Record the answer to "Is this your device?" for the current sign-in.

    Yes: remember this browser so later sign-ins skip the question.
    No: treat the session as shared (it ends when the browser closes) and email
    the account owner, in case the sign-in was not theirs.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        # The question belongs to whoever signed in, even while an admin is
        # viewing as someone else.
        user = getattr(request, 'real_user', request.user)
        if not request.session.get(DEVICE_CHECK_KEY):
            return Response(
                {'detail': 'There is no device question to answer.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = DeviceCheckSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        del request.session[DEVICE_CHECK_KEY]
        if serializer.validated_data['trusted']:
            request.session[DEVICE_MODE_KEY] = 'trusted'
            response = Response({'session': session_info(request)})
            trust_device(response, request, user)
            return response

        request.session[DEVICE_MODE_KEY] = 'shared'
        request.session.set_expiry(0)
        try:
            notify_unrecognized_sign_in(user)
        except Exception:
            logger.exception('Could not send unrecognized sign-in notification.')
        return Response({'session': session_info(request)})


@method_decorator(never_cache, name='dispatch')
class LogoutView(APIView):
    """End the session: delete it server-side and expire the session cookie.

    Open to anonymous callers so a session that already expired still gets a
    clean 204 and the browser drops its stale cookie. Logged-in callers still go
    through SessionAuthentication's CSRF check.
    """

    permission_classes = ()

    def post(self, request):
        if getattr(request, 'impersonation_active', False):
            # Logging out also ends the admin's view-as session; keep the audit
            # trail complete as AdminImpersonationStopView does.
            AdminImpersonationEvent.objects.create(
                admin=request.real_user,
                target=request.user,
                target_role=get_account_type(request.user),
                impersonator_role=impersonator_role(request.session),
                action='stop',
                reason='signed_out',
                ip_address=client_ip(request),
            )
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


@hide_sensitive_data
class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        user = request.user
        # Checked before the new password, so a hijacked session cannot change
        # it, or learn which earlier passwords the account used.
        error = current_password_error(user, request.data.get('current_password'))
        if error:
            return error
        serializer = ChangePasswordSerializer(data=request.data, context={'user': user})
        serializer.is_valid(raise_exception=True)
        user.set_password(serializer.validated_data['password'])
        mark_password_change(
            user, PasswordChangeEvent.SELF_CHANGE, changed_by=user, request=request
        )
        user.save()

        return Response(
            {'detail': 'Password changed successfully.'},
            status=status.HTTP_200_OK,
        )


PASSWORD_RESET_REQUEST_MESSAGE = (
    'If an account uses that email address, a password reset link has been sent.'
)
PASSWORD_RESET_INVALID_LINK_MESSAGE = 'This password reset link is invalid or has expired.'


class PasswordResetRequestView(AnonymousAPIView):
    """Email a reset link. The response never reveals whether an account exists."""

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email']

        # One email per address per cooldown window stops the endpoint being used
        # to spam a mailbox. Throttled and unknown addresses get the same reply.
        digest = hashlib.sha256(email.casefold().encode()).hexdigest()
        if cache.add(f'password_reset:{digest}', '1', settings.PASSWORD_RESET_REQUEST_COOLDOWN):
            # Delivery happens off the request path, so neither its duration nor
            # its failures change the response for known addresses.
            send_password_reset_emails_in_background(find_resettable_users(email))

        return Response({'detail': PASSWORD_RESET_REQUEST_MESSAGE})


@hide_sensitive_data
class PasswordResetConfirmView(AnonymousAPIView):
    """Set a new password using the uid/token from the emailed link."""

    def post(self, request):
        uid = request.data.get('uid')
        token = request.data.get('token')
        user = user_from_uid(uid) if isinstance(uid, str) else None
        if (
            user is None
            # Administrators never reset by email: their passwords change only
            # inside the signed-in app, so a link for one is never honored here.
            or user.is_staff
            or user.is_superuser
            or not isinstance(token, str)
            or not token_is_valid(user, token)
        ):
            return Response(
                {'detail': PASSWORD_RESET_INVALID_LINK_MESSAGE},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ChangePasswordSerializer(data=request.data, context={'user': user})
        serializer.is_valid(raise_exception=True)
        # The new password hash signs out every existing session: each one stores
        # a hash derived from the old password, and AuthenticationMiddleware
        # deletes any session whose hash no longer matches on its next request.
        # It also invalidates this reset link, since the token covers the hash.
        user.set_password(serializer.validated_data['password'])
        mark_password_change(user, PasswordChangeEvent.EMAIL_RESET, request=request)
        user.save()
        # Whoever reset the password may not be the person who trusted those
        # browsers, so every device has to answer the question again.
        revoke_devices(user)

        try:
            notify_password_reset(user)
        except Exception:
            logger.exception('Could not send password reset notification.')

        return Response({'detail': 'Your password has been reset. You can now sign in.'})


class PasswordPolicyView(AnonymousAPIView):
    """Publish the password requirements so forms never hard-code them."""

    def get(self, request):
        return Response(
            {
                'requirements': password_requirements(),
                'special_characters': ''.join(sorted(PASSWORD_SPECIAL_CHARACTERS)),
            }
        )


@method_decorator(ensure_csrf_cookie, name='dispatch')
class CSRFView(AnonymousAPIView):
    def get(self, request):
        return Response(status=status.HTTP_204_NO_CONTENT)
