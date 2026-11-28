"""Audit records for administrator password changes.

Administrator passwords are only ever changed inside the signed-in web app:
an administrator changes their own on the Account page, or another
MFA-enrolled administrator sets a new one (views.admin_password_reset).
There is no emailed reset link for administrators at all, so a compromised
inbox can never reach a privileged account (see find_resettable_users).

An administrator who cannot sign in is reset on the server with
`manage.py changepassword <username>`.
"""

from accounts.models import AdminPasswordResetEvent


def record_admin_reset_event(target, action, requested_by=None, ip_address=None):
    AdminPasswordResetEvent.objects.create(
        target=target,
        requested_by=requested_by,
        action=action,
        ip_address=ip_address,
    )
