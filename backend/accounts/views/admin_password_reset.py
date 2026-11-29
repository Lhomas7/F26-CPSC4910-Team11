import logging

from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from ..middleware import client_ip
from ..models import PasswordChangeEvent
from ..permissions import MFAEnrolled
from ..sensitive import hide_sensitive_data
from ..serializers import ChangePasswordSerializer
from ..services.admin_password_reset import record_admin_reset_event
from ..services.device_trust import revoke_devices
from ..services.notify import notify_password_reset
from ..services.password_audit import mark_password_change
from ..services.reauth import current_password_error

logger = logging.getLogger(__name__)


@method_decorator(never_cache, name='dispatch')
@hide_sensitive_data
class AdminSetPasswordView(APIView):
    """An administrator sets a new password for another driver, sponsor, or administrator.

    Needs an MFA-enrolled administrator who re-enters their own password. The
    new password follows the same rules as any password change. Setting it ends
    the target's sessions and forgets their trusted browsers, the target is told
    by email and in-app, and the change is recorded with the administrator and
    IP address. Administrators change their own password on the Account page.
    """

    permission_classes = [IsAdminUser, MFAEnrolled]

    def post(self, request, user_id):
        requester = request.user
        error = current_password_error(requester, request.data.get('current_password'))
        if error:
            return error

        target = get_object_or_404(get_user_model().objects.exclude(pk=requester.pk), pk=user_id)
        serializer = ChangePasswordSerializer(data=request.data, context={'user': target})
        serializer.is_valid(raise_exception=True)
        target.set_password(serializer.validated_data['password'])
        mark_password_change(
            target, PasswordChangeEvent.ADMIN_SET, changed_by=requester, request=request
        )
        target.save()
        # Changing the hash ends the target's sessions; trusted browsers must
        # answer "Is this your device?" again.
        revoke_devices(target)
        record_admin_reset_event(
            target, 'admin_set', requested_by=requester, ip_address=client_ip(request)
        )
        logger.info('Administrator %s set a new password for user %s.', requester.pk, target.pk)
        try:
            notify_password_reset(target)
        except Exception:
            logger.exception('Could not send password change notification.')

        return Response(
            {
                'detail': (
                    'The password was changed. They have been signed out everywhere '
                    'and notified by email.'
                )
            }
        )
