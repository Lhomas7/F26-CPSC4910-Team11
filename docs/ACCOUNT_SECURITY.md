# Account security

How the backend protects sign-in, stored data, and administrator access. Everything
here is enforced by Django; the React app only reflects it.

## Personal information

- Every endpoint that returns personal data scopes its queryset on the server from
  `request.user` (sponsors see only drivers with an active membership in their company,
  admins use `/api/admin/...`). A record outside that scope is a `404`, not a `403`.
  `/api/sponsor/drivers/` is sponsor-only; drivers and admins get a `403`.
- A driver can belong to several sponsors. Each sponsor sees only its own membership
  status, point balance, and point history for that driver, never the driver's other
  sponsors.
- Driver records returned to sponsors carry no email or phone number.
- Personal-data responses are sent with `Cache-Control: no-store`.
- Linking a driver by username sends that driver a pending application to the sponsor's
  organization only. An unknown username always gets the same generic answer, and the
  response never mentions the driver's other sponsors.

## Sign-in lockout

`accounts/services/login_throttle.py`. After `LOGIN_MAX_FAILED_ATTEMPTS` (5) failures
inside `LOGIN_LOCKOUT_MINUTES` (15) for one username, `/login/`, `/login/mfa/` and
`/login/mfa/request-code/` answer `429` with a `Retry-After` header, even for the right
password. It applies to admin, sponsor and driver accounts alike, counts wrong MFA codes,
and treats unknown usernames the same as real ones. It is based on `LoginAttempt` rows,
so it works across server processes. Refused attempts are not recorded, so an attacker
cannot keep a lock alive by hammering it.

## Data at rest

- Passwords: PBKDF2-HMAC-SHA256, a random per-password salt, set explicitly in
  `PASSWORD_HASHERS`. MFA codes and backup codes use the same hashers.
- Phone numbers (`Driver.phone_number`, `MFASettings.phone_number`) are encrypted with
  Fernet through `accounts.fields.EncryptedCharField`; TOTP seeds already were.
- Encrypted columns cannot be searched or sorted in SQL.
- Not encrypted in the app: email addresses (used for lookup). Turn on RDS storage
  encryption for the database as the base layer.

## Administrator View-As eligibility

Starting View-As requires an authenticated staff administrator whose required
MFA is enrolled. The target must be an active Driver or Sponsor. When the
target's role or Sponsor Organization requires MFA, the target must complete
enrollment before an administrator can enter View-As. Viewing an account does
not grant permission to enroll or change its security methods on its behalf.

The start endpoint checks eligibility before storing a session or creating a
successful `start` audit event. Rejections retain the existing `detail` message
and include a stable `code`:

- `view_as_invalid_role`: the target is not a Driver or Sponsor.
- `view_as_inactive_target`: the target account is inactive.
- `view_as_target_mfa_required`: the target has required MFA without enrollment.
- `view_as_already_active`: a View-As session is already active.

Administrator Driver and Sponsor detail responses include a read-only
`view_as` object with `eligible`, `code`, and `detail`. Their account pages use
this metadata to disable the View-As action and explain the restriction before
opening the confirmation dialog. The start endpoint still checks eligibility
again because the target's policy or account state can change after loading.

Active sessions recheck target eligibility on every request. Expiration,
deletion, deactivation, loss of an eligible role, or loss of required MFA ends
View-As. Invalid or timezone-naive start timestamps are treated as expired.

An ended session is reported as inactive impersonation metadata on `/api/me/`,
including a `code` such as `view_as_expired` or `view_as_target_deleted`.
Other API requests return `409` until the client acknowledges the return using
the existing stop endpoint. This prevents a request intended for the viewed
user from silently executing as the administrator. Stop also succeeds when it
races automatic expiration. The shared API client handles this response by
restoring the administrator identity and showing the existing session-ended
notice. Detection occurs on the next API request; idle polling is not added.

### What an administrator can do while viewing as a user

View-As shows the application exactly as the user sees it, and the administrator
can walk through that user's flows. As a Driver, that includes applying to
sponsors, switching the active sponsor, and using the cart and checkout. As a
Sponsor, it includes approving and removing drivers, awarding, deducting, and
undoing points, editing driver details, notes, and alerts, point behaviors, the
catalog, and the organization's details, exchange rate, and point limits.

Changes that belong only to the account owner stay blocked with `403`: the
user's own profile, password, MFA, and notifications, plus every `/api/admin/`
write. Sponsor team membership (activating or deactivating teammates) and bulk
uploads also stay blocked.

Each successful change made during View-As (any non-GET `/api/` request other
than stopping View-As or signing out) is recorded as an `AdminImpersonationEvent`
with action `action`, the administrator, the viewed user, the request method and
path in `reason`, and the IP address. A sponsor application submitted this way
also lists the administrator as the actor in its status change history.

### View-As audit trail

`AdminImpersonationEvent` records `start`, `stop`, `expire`, `invalidate`, and
`action` (a change made while viewing as the user; see above).
Automatic termination stores a stable `reason` code. Manual return uses
`view_as_stopped`; signing out uses `signed_out`. An administrator session
timeout records `session_expired` before clearing authentication.

Loss of administrator privileges ends authentication. Loss of required
administrator MFA ends View-As and returns to the MFA enrollment gate.
Target deletion, an ineligible target role, deactivation, and required-MFA loss
are recorded as invalidations. The original viewed role is retained in session
metadata; deleted account foreign keys remain nullable. Existing audit rows
retain an empty reason because their historical reason cannot be reconstructed.

Migration `accounts.0013_impersonation_termination_reason` adds this metadata.
Apply it before running the updated backend. Events remain read-only in Django
administration, where action and reason can be filtered. Acknowledging an
automatically ended session does not add a second terminal event. These are
request-based records, not a guarantee of deduplication between simultaneous
requests; a database-backed session identity would be needed for that guarantee.

## Administrator passwords

Administrator passwords are changed only inside the signed-in web app. There is no emailed
reset link for an administrator: the public "Forgot password" flow ignores admin accounts
and refuses admin links, so a compromised inbox can never reach a privileged account.

- **Their own:** administrators use the same **Password** panel on the Account page as every
  other user (`POST /api/change-password/`, current password required).
- **Another user's:** on a driver, sponsor, or other administrator's account page, an
  MFA-enrolled admin chooses **Set a new password**, enters the new password twice and their
  own password (`POST /api/admin/users/<id>/set-password/`). The new password follows the
  normal policy and history rules. It cannot target the admin's own account or be used while
  viewing as another user. Setting it ends the target's sessions, forgets their trusted
  devices, emails and notifies the target, and writes an `AdminPasswordResetEvent` with
  action `admin_set`, the admin, and the IP address (visible read-only in Django admin).
- **Locked out entirely:** an administrator who cannot sign in and has no other
  administrator available is reset on the server with
  `python manage.py changepassword <username>`.
