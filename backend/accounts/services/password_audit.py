"""Label password changes so the audit log records who changed what, and how.

Every password change is written to PasswordChangeEvent by the post_save
signal in accounts.signals, so changes made through Django admin or
`manage.py changepassword` are still recorded (as "other"). Code paths that
know more call mark_password_change() after set_password() and before
save(), and the signal stores that label instead.
"""

from accounts.models import PasswordChangeEvent

AUDIT_ATTRIBUTE = '_password_change_audit'


def mark_password_change(user, change_type, *, changed_by=None, request=None):
    """Describe the password change that the next save of `user` stores."""
    if change_type not in dict(PasswordChangeEvent.CHANGE_TYPE_CHOICES):
        raise ValueError(f'Unknown password change type: {change_type}')
    ip_address = None
    if request is not None:
        from accounts.middleware import client_ip

        ip_address = client_ip(request)
        # View As never reaches password endpoints, but record the real person.
        if getattr(request, 'impersonation_active', False):
            changed_by = request.real_user
    if changed_by is not None and not changed_by.is_authenticated:
        changed_by = None
    setattr(user, AUDIT_ATTRIBUTE, (change_type, changed_by, ip_address))


def record_password_change(user, *, created):
    """Write the audit row for a saved password change. Called by the signal."""
    label = getattr(user, AUDIT_ATTRIBUTE, None)
    if label is None:
        default = PasswordChangeEvent.ACCOUNT_CREATED if created else PasswordChangeEvent.OTHER
        label = (default, None, None)
    else:
        delattr(user, AUDIT_ATTRIBUTE)
    change_type, changed_by, ip_address = label
    PasswordChangeEvent.objects.create(
        user=user,
        username=user.get_username(),
        changed_by=changed_by,
        change_type=change_type,
        ip_address=ip_address,
    )
