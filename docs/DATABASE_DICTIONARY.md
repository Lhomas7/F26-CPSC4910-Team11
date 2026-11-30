# Team11 database data dictionary

Reviewed: 2026-11-29.

Generated from the checked-in [Workbench columns](database/columns.csv) and
[foreign-key metadata](database/relationships.csv), with Django model annotations.
These files contain schema metadata only, not user records or credentials.

## Repository comparison

The offline comparison checks table/column presence, nullability, and FK targets, including Django auto-created join tables.
It also compares single-column uniqueness, unique-together keys, named unique constraints, named index column order/direction,
named CHECK presence/enforcement, and applied migration names/dependencies using the corrected exports.
It does not connect to AWS or apply migrations. Types/defaults and SQL CHECK-expression equivalence are not exhaustively compared.

No table/column, nullability, or FK-target differences were found between the supplied export and the current model metadata.

Inventories: 111 indexes (66 unique, including primary keys), 22 CHECK constraints, 81 applied migrations, 0 exported triggers.

No differences found by the index/constraint-presence/migration checks described above.
All repository migration files are recorded as applied, with their dependencies present in the export.

No triggers were returned in the supplied inventory. Metadata visibility depends on the exporting account’s privileges.
Completed-sale immutability is enforced by application model/service behavior; this inventory does not show a database trigger enforcing it.


## Repository migration endpoints

These are the repository graph leaves. Their applied status is checked against the supplied migration export above.

- `about_page.0002_add_sprint3_release`
- `accounts.0029_sponsor_company_is_active`
- `admin.0003_logentry_add_action_flag_choices`
- `auth.0012_alter_user_first_name_max_length`
- `catalog.0008_redemption_status`
- `contenttypes.0002_remove_content_type_name`
- `drivers.0017_recurring_point_rule`
- `reports.0002_completedsale_cancelled_at`
- `sessions.0001_initial`

Do not create replacement tables or hand-edit the shared schema from an ERD.
If a deployment is behind, inspect `python manage.py migrate --plan` against its configured database
and use the existing migrations as described in [the migration guide](MIGRATIONS.md).

## Field conventions

- `Default` and `Key` below are literal export values. `NULL` can mean no server default; it is not evidence that Django supplies no default.
- `MUL` means MySQL reports a non-unique/indexed key indicator; it is not a complete index definition.
- `UNI` is a MySQL column indicator, not a full description of a composite unique key.
- Django defaults and `auto_now`/`auto_now_add` normally run in application code.
- SQL delete/update rules are from MySQL; ORM policies such as `PROTECT`, `CASCADE`, and `SET_NULL` are listed separately.
- Completed sales store gross USD with two decimals and the exact project share with four; UI currency rounding does not alter those fields.

## `about_page_aboutpagerelease`

Django model: `about_page.AboutPageRelease`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| team_number | smallint unsigned | NO | NULL | — | — |
| version_number | varchar(30) | NO | NULL | UNI | — |
| release_date | date | NO | NULL | — | — |
| product_name | varchar(100) | NO | NULL | — | — |
| product_description | longtext | NO | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| updated_at | datetime(6) | NO | NULL | — | — |

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| PRIMARY | Yes | id | BTREE | YES |
| version_number | Yes | version_number | BTREE | YES |

Exported CHECK constraints:

| Name | Enforced | SQL expression |
| --- | --- | --- |
| about_page_aboutpagerelease_chk_1 | YES | `` (`team_number` >= 0) `` |

## `accounts_accountprofile`

Django model: `accounts.AccountProfile`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| profile_picture | varchar(100) | YES | NULL | — | — |
| user_id | int | NO | NULL | UNI | — |

- `user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| PRIMARY | Yes | id | BTREE | YES |
| user_id | Yes | user_id | BTREE | YES |

## `accounts_adminimpersonationevent`

Django model: `accounts.AdminImpersonationEvent`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| target_role | varchar(10) | NO | NULL | — | — |
| action | varchar(10) | NO | NULL | — | — |
| ip_address | char(39) | YES | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| admin_id | int | YES | NULL | MUL | — |
| target_id | int | YES | NULL | MUL | — |
| reason | varchar(64) | NO | NULL | — | — |
| impersonator_role | varchar(10) | NO | NULL | — | — |

- `admin_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

- `target_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| accounts_adminimpers_admin_id_87e1ddd6_fk_auth_user | No | admin_id | BTREE | YES |
| accounts_adminimpers_target_id_951e7ac4_fk_auth_user | No | target_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `accounts_adminpasswordresetevent`

Django model: `accounts.AdminPasswordResetEvent`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| action | varchar(12) | NO | NULL | — | — |
| ip_address | char(39) | YES | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| requested_by_id | int | YES | NULL | MUL | — |
| target_id | int | YES | NULL | MUL | — |

- `requested_by_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

- `target_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| accounts_adminpasswo_requested_by_id_7002efe7_fk_auth_user | No | requested_by_id | BTREE | YES |
| accounts_adminpasswo_target_id_b049541a_fk_auth_user | No | target_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `accounts_drivernotificationpreferences`

Django model: `accounts.DriverNotificationPreferences`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| points_added_enabled | tinyint(1) | NO | NULL | — | — |
| points_removed_enabled | tinyint(1) | NO | NULL | — | — |
| email_enabled | tinyint(1) | NO | NULL | — | — |
| sms_enabled | tinyint(1) | NO | NULL | — | — |
| updated_at | datetime(6) | NO | NULL | — | — |
| driver_id | bigint | NO | NULL | UNI | — |
| new_products_enabled | tinyint(1) | NO | NULL | — | — |
| reward_purchase_enabled | tinyint(1) | NO | NULL | — | — |

- `driver_id` → `drivers_driver.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| driver_id | Yes | driver_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `accounts_loginattempt`

Django model: `accounts.LoginAttempt`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| username | varchar(150) | NO | NULL | MUL | — |
| timestamp | datetime(6) | NO | NULL | — | — |
| successful | tinyint(1) | NO | NULL | — | — |
| user_id | int | YES | NULL | MUL | — |

- `user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

Repository declarations (compare with the exported definitions below):

- `accounts_lo_user_id_6a9788_idx`: index on `user, -timestamp`.
- `loginattempt_throttle_idx`: index on `username, successful, timestamp`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| accounts_lo_user_id_6a9788_idx | No | user_id, timestamp DESC | BTREE | YES |
| loginattempt_throttle_idx | No | username, successful, timestamp | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `accounts_mfabackupcode`

Django model: `accounts.MFABackupCode`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| code_hash | varchar(128) | NO | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| used_at | datetime(6) | YES | NULL | — | — |
| user_id | int | NO | NULL | MUL | — |

- `user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Repository declarations (compare with the exported definitions below):

- `mfabackup_user_used_idx`: index on `user, used_at`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| mfabackup_user_used_idx | No | user_id, used_at | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `accounts_mfacode`

Django model: `accounts.MFACode`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| purpose | varchar(10) | NO | NULL | — | — |
| method | varchar(10) | NO | NULL | — | — |
| code_hash | varchar(128) | NO | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| expires_at | datetime(6) | NO | NULL | — | — |
| attempts | smallint unsigned | NO | NULL | — | — |
| used | tinyint(1) | NO | NULL | — | — |
| user_id | int | NO | NULL | MUL | — |

- `user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Repository declarations (compare with the exported definitions below):

- `mfacode_user_purpose_used_idx`: index on `user, purpose, used`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| mfacode_user_purpose_used_idx | No | user_id, purpose, used | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

Exported CHECK constraints:

| Name | Enforced | SQL expression |
| --- | --- | --- |
| accounts_mfacode_chk_1 | YES | `` (`attempts` >= 0) `` |

## `accounts_mfasettings`

Django model: `accounts.MFASettings`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| totp_secret_encrypted | longblob | YES | NULL | — | — |
| totp_enabled | tinyint(1) | NO | NULL | — | — |
| email_enabled | tinyint(1) | NO | NULL | — | — |
| sms_enabled | tinyint(1) | NO | NULL | — | — |
| phone_number | longtext | YES | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| updated_at | datetime(6) | NO | NULL | — | — |
| user_id | int | NO | NULL | UNI | — |
| pending_phone_number | longtext | YES | NULL | — | — |

- `user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| PRIMARY | Yes | id | BTREE | YES |
| user_id | Yes | user_id | BTREE | YES |

## `accounts_notification`

Django model: `accounts.Notification`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| category | varchar(20) | NO | NULL | — | — |
| message | varchar(1000) | NO | NULL | — | — |
| read | tinyint(1) | NO | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| user_id | int | NO | NULL | MUL | — |

- `user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Repository declarations (compare with the exported definitions below):

- `notification_user_read_idx`: index on `user, read, created_at`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| notification_user_read_idx | No | user_id, read, created_at | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `accounts_passwordchangeevent`

Django model: `accounts.PasswordChangeEvent`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| username | varchar(150) | NO | NULL | — | — |
| change_type | varchar(20) | NO | NULL | — | — |
| ip_address | char(39) | YES | NULL | — | — |
| created_at | datetime(6) | NO | NULL | MUL | — |
| changed_by_id | int | YES | NULL | MUL | — |
| user_id | int | YES | NULL | MUL | — |

- `changed_by_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

- `user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

Repository declarations (compare with the exported definitions below):

- `password_event_time_idx`: index on `created_at`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| accounts_passwordcha_changed_by_id_05b1ec85_fk_auth_user | No | changed_by_id | BTREE | YES |
| accounts_passwordchangeevent_user_id_cb7e84ac_fk_auth_user_id | No | user_id | BTREE | YES |
| password_event_time_idx | No | created_at | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `accounts_passwordhistory`

Django model: `accounts.PasswordHistory`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| password_hash | varchar(128) | NO | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| user_id | int | NO | NULL | MUL | — |

- `user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| accounts_passwordhistory_user_id_65d84ae8_fk_auth_user_id | No | user_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `accounts_registrationemailcode`

Django model: `accounts.RegistrationEmailCode`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| email | varchar(254) | NO | NULL | MUL | — |
| code_hash | varchar(128) | NO | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| expires_at | datetime(6) | NO | NULL | — | — |
| attempts | smallint unsigned | NO | NULL | — | — |
| used | tinyint(1) | NO | NULL | — | — |

Repository declarations (compare with the exported definitions below):

- `regcode_email_used_idx`: index on `email, used`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| PRIMARY | Yes | id | BTREE | YES |
| regcode_email_used_idx | No | email, used | BTREE | YES |

Exported CHECK constraints:

| Name | Enforced | SQL expression |
| --- | --- | --- |
| accounts_registrationemailcode_chk_1 | YES | `` (`attempts` >= 0) `` |

## `accounts_registrationsettings`

Django model: `accounts.RegistrationSettings`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| email_verification_required | tinyint(1) | NO | NULL | — | — |
| updated_at | datetime(6) | NO | NULL | — | — |
| support_email | varchar(254) | NO | NULL | — | — |
| support_phone | varchar(16) | NO | NULL | — | — |

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| PRIMARY | Yes | id | BTREE | YES |

## `accounts_sponsoraccount`

Django model: `accounts.SponsorAccount`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| created_at | datetime(6) | NO | NULL | — | — |
| user_id | int | NO | NULL | UNI | — |
| company_id | bigint | NO | NULL | MUL | — |

- `company_id` → `accounts_sponsorcompany.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

- `user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| accounts_sponsoracco_company_id_9b8dc0f3_fk_accounts_ | No | company_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |
| user_id | Yes | user_id | BTREE | YES |

## `accounts_sponsorcompany`

Django model: `accounts.SponsorCompany`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| name | varchar(200) | NO | NULL | UNI | — |
| created_at | datetime(6) | NO | NULL | — | — |
| driver_mfa_required | tinyint(1) | NO | NULL | — | — |
| points_per_dollar | int unsigned | NO | NULL | — | — |
| contact_email | varchar(254) | NO | NULL | — | — |
| contact_phone | varchar(16) | NO | NULL | — | — |
| description | longtext | NO | NULL | — | — |
| website | varchar(200) | NO | NULL | — | — |
| support_contact_name | varchar(100) | NO | NULL | — | — |
| support_email | varchar(254) | NO | NULL | — | — |
| support_hours | varchar(200) | NO | NULL | — | — |
| support_phone | varchar(16) | NO | NULL | — | — |
| max_points_per_transaction | int unsigned | YES | NULL | — | — |
| min_points_per_transaction | int unsigned | YES | NULL | — | — |
| is_active | tinyint(1) | NO | NULL | — | — |

Repository declarations (compare with the exported definitions below):

- `sponsor_catalog_rate_range`: `CheckConstraint`; `<CheckConstraint: condition=(AND: ('points_per_dollar__gte', 1), ('points_per_dollar__lte', 100000)) name='sponsor_catalog_rate_range'>`.
- `sponsor_point_limits_ordered`: `CheckConstraint`; `<CheckConstraint: condition=(OR: ('min_points_per_transaction__isnull', True), ('max_points_per_transaction__isnull', True), ('min_points_per_transaction__lte', F(max_points_per_transaction))) name='sponsor_point_limits_ordered'>`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| name | Yes | name | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

Exported CHECK constraints:

| Name | Enforced | SQL expression |
| --- | --- | --- |
| accounts_sponsorcompany_chk_1 | YES | `` (`points_per_dollar` >= 0) `` |
| accounts_sponsorcompany_chk_2 | YES | `` (`max_points_per_transaction` >= 0) `` |
| accounts_sponsorcompany_chk_3 | YES | `` (`min_points_per_transaction` >= 0) `` |
| sponsor_catalog_rate_range | YES | `` ((`points_per_dollar` >= 1) and (`points_per_dollar` <= 100000)) `` |
| sponsor_point_limits_ordered | YES | `` ((`min_points_per_transaction` is null) or (`max_points_per_transaction` is null) or (`min_points_per_transaction` <= `max_points_per_transaction`)) `` |

## `accounts_sponsordriveralert`

Django model: `accounts.SponsorDriverAlert`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| on_points_added | tinyint(1) | NO | NULL | — | — |
| on_points_removed | tinyint(1) | NO | NULL | — | — |
| updated_at | datetime(6) | NO | NULL | — | — |
| driver_id | bigint | NO | NULL | MUL | — |
| sponsor_account_id | bigint | NO | NULL | MUL | — |

- `driver_id` → `drivers_driver.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

- `sponsor_account_id` → `accounts_sponsoraccount.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Repository declarations (compare with the exported definitions below):

- `sponsor_driver_alert_unique`: `UniqueConstraint`; `<UniqueConstraint: fields=('sponsor_account', 'driver') name='sponsor_driver_alert_unique'>`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| accounts_sponsordriv_driver_id_857ffb8f_fk_drivers_d | No | driver_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |
| sponsor_driver_alert_unique | Yes | sponsor_account_id, driver_id | BTREE | YES |

## `accounts_sponsornotificationpreferences`

Django model: `accounts.SponsorNotificationPreferences`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| email_enabled | tinyint(1) | NO | NULL | — | — |
| updated_at | datetime(6) | NO | NULL | — | — |
| sponsor_account_id | bigint | NO | NULL | UNI | — |

- `sponsor_account_id` → `accounts_sponsoraccount.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| PRIMARY | Yes | id | BTREE | YES |
| sponsor_account_id | Yes | sponsor_account_id | BTREE | YES |

## `accounts_trusteddevice`

Django model: `accounts.TrustedDevice`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| token_hash | varchar(64) | NO | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| last_used_at | datetime(6) | NO | NULL | — | — |
| user_id | int | NO | NULL | MUL | — |

- `user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Repository declarations (compare with the exported definitions below):

- `trusteddevice_user_token_idx`: index on `user, token_hash`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| PRIMARY | Yes | id | BTREE | YES |
| trusteddevice_user_token_idx | No | user_id, token_hash | BTREE | YES |

## `auth_group`

Django model: `auth.Group`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | int | NO | NULL | PRI | auto_increment |
| name | varchar(150) | NO | NULL | UNI | — |

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| name | Yes | name | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `auth_group_permissions`

Django model: `auth.Group_permissions`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| group_id | int | NO | NULL | MUL | — |
| permission_id | int | NO | NULL | MUL | — |

- `permission_id` → `auth_permission.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

- `group_id` → `auth_group.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Repository declarations (compare with the exported definitions below):

- Unique together: `group, permission` (Django field names).

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| auth_group_permissio_permission_id_84c5c92e_fk_auth_perm | No | permission_id | BTREE | YES |
| auth_group_permissions_group_id_permission_id_0cd325b0_uniq | Yes | group_id, permission_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `auth_permission`

Django model: `auth.Permission`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | int | NO | NULL | PRI | auto_increment |
| name | varchar(255) | NO | NULL | — | — |
| content_type_id | int | NO | NULL | MUL | — |
| codename | varchar(100) | NO | NULL | — | — |

- `content_type_id` → `django_content_type.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Repository declarations (compare with the exported definitions below):

- Unique together: `content_type, codename` (Django field names).

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| auth_permission_content_type_id_codename_01ab375a_uniq | Yes | content_type_id, codename | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `auth_user`

Django model: `auth.User`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | int | NO | NULL | PRI | auto_increment |
| password | varchar(128) | NO | NULL | — | — |
| last_login | datetime(6) | YES | NULL | — | — |
| is_superuser | tinyint(1) | NO | NULL | — | — |
| username | varchar(150) | NO | NULL | UNI | — |
| first_name | varchar(150) | NO | NULL | — | — |
| last_name | varchar(150) | NO | NULL | — | — |
| email | varchar(254) | NO | NULL | — | — |
| is_staff | tinyint(1) | NO | NULL | — | — |
| is_active | tinyint(1) | NO | NULL | — | — |
| date_joined | datetime(6) | NO | NULL | — | — |

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| PRIMARY | Yes | id | BTREE | YES |
| username | Yes | username | BTREE | YES |

## `auth_user_groups`

Django model: `auth.User_groups`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| user_id | int | NO | NULL | MUL | — |
| group_id | int | NO | NULL | MUL | — |

- `group_id` → `auth_group.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

- `user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Repository declarations (compare with the exported definitions below):

- Unique together: `user, group` (Django field names).

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| auth_user_groups_group_id_97559544_fk_auth_group_id | No | group_id | BTREE | YES |
| auth_user_groups_user_id_group_id_94350c0c_uniq | Yes | user_id, group_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `auth_user_user_permissions`

Django model: `auth.User_user_permissions`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| user_id | int | NO | NULL | MUL | — |
| permission_id | int | NO | NULL | MUL | — |

- `permission_id` → `auth_permission.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

- `user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Repository declarations (compare with the exported definitions below):

- Unique together: `user, permission` (Django field names).

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| auth_user_user_permi_permission_id_1fbb5f2c_fk_auth_perm | No | permission_id | BTREE | YES |
| auth_user_user_permissions_user_id_permission_id_14a6b632_uniq | Yes | user_id, permission_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `catalog_cancelledcheckout`

Django model: `catalog.CancelledCheckout`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| idempotency_key | char(32) | NO | NULL | — | — |
| cancelled_at | datetime(6) | NO | NULL | — | — |
| driver_id | bigint | NO | NULL | MUL | — |

- `driver_id` → `drivers_driver.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Repository declarations (compare with the exported definitions below):

- `catalog_driver_cancelled_checkout_unique`: `UniqueConstraint`; `<UniqueConstraint: fields=('driver', 'idempotency_key') name='catalog_driver_cancelled_checkout_unique'>`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| catalog_driver_cancelled_checkout_unique | Yes | driver_id, idempotency_key | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `catalog_cartitem`

Django model: `catalog.CartItem`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| added_at | datetime(6) | NO | NULL | — | — |
| driver_id | bigint | NO | NULL | MUL | — |
| product_id | bigint | NO | NULL | MUL | — |

- `driver_id` → `drivers_driver.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

- `product_id` → `catalog_catalogproduct.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Repository declarations (compare with the exported definitions below):

- `catalog_cart_driver_product_unique`: `UniqueConstraint`; `<UniqueConstraint: fields=('driver', 'product') name='catalog_cart_driver_product_unique'>`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| catalog_cart_driver_product_unique | Yes | driver_id, product_id | BTREE | YES |
| catalog_cartitem_product_id_4f21e3b4_fk_catalog_c | No | product_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `catalog_catalogproduct`

Django model: `catalog.CatalogProduct`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| name | varchar(200) | NO | NULL | — | — |
| description | longtext | NO | NULL | — | — |
| image_url | varchar(2048) | NO | NULL | — | — |
| price_usd | decimal(12,2) | NO | NULL | — | — |
| is_available | tinyint(1) | NO | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| updated_at | datetime(6) | NO | NULL | — | — |
| sponsor_id | bigint | NO | NULL | MUL | — |
| external_product_id | varchar(255) | YES | NULL | — | — |
| last_synced_at | datetime(6) | YES | NULL | — | — |
| provider | varchar(100) | YES | NULL | — | — |
| is_featured | tinyint(1) | NO | NULL | — | — |

- `sponsor_id` → `accounts_sponsorcompany.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `PROTECT`.

Repository declarations (compare with the exported definitions below):

- `catalog_product_price_nonnegative`: `CheckConstraint`; `<CheckConstraint: condition=(AND: ('price_usd__gte', 0)) name='catalog_product_price_nonnegative'>`.
- `catalog_product_name_nonempty`: `CheckConstraint`; `<CheckConstraint: condition=(NOT (AND: ('name', ''))) name='catalog_product_name_nonempty'>`.
- `catalog_provider_identity_pair`: `CheckConstraint`; `<CheckConstraint: condition=(OR: (AND: ('external_product_id__isnull', True), ('provider__isnull', True)), (AND: ('external_product_id__isnull', False), ('provider__isnull', False), (NOT (AND: ('provider', ''))), (NOT (AND: ('external_product_id', ''))))) name='catalog_provider_identity_pair'>`.
- `catalog_sponsor_provider_product_unique`: `UniqueConstraint`; `<UniqueConstraint: fields=('sponsor', 'provider', 'external_product_id') name='catalog_sponsor_provider_product_unique'>`.
- `catalog_sponsor_available_idx`: index on `sponsor, is_available`.
- `catalog_sponsor_featured_idx`: index on `sponsor, is_featured`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| catalog_sponsor_available_idx | No | sponsor_id, is_available | BTREE | YES |
| catalog_sponsor_featured_idx | No | sponsor_id, is_featured | BTREE | YES |
| catalog_sponsor_provider_product_unique | Yes | sponsor_id, provider, external_product_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

Exported CHECK constraints:

| Name | Enforced | SQL expression |
| --- | --- | --- |
| catalog_product_name_nonempty | YES | `` (`name` <> _utf8mb4\'\') `` |
| catalog_product_price_nonnegative | YES | `` (`price_usd` >= 0) `` |
| catalog_provider_identity_pair | YES | `` (((`external_product_id` is null) and (`provider` is null)) or ((`external_product_id` is not null) and (`provider` is not null) and ((`provider` <> _utf8mb4\'\') or (`provider` is null)) and ((`external_product_id` <> _utf8mb4\'\') or (`external_product_id` is null)))) `` |

## `catalog_redemption`

Django model: `catalog.Redemption`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| total_points | bigint unsigned | NO | NULL | — | — |
| completed_at | datetime(6) | NO | NULL | — | — |
| driver_id | bigint | NO | NULL | MUL | — |
| sale_id | bigint | NO | NULL | UNI | — |
| sponsor_id | bigint | NO | NULL | MUL | — |
| balance_after | bigint unsigned | YES | NULL | — | — |
| idempotency_key | char(32) | YES | NULL | — | — |
| status | varchar(10) | NO | NULL | — | — |
| status_changed_at | datetime(6) | YES | NULL | — | — |
| status_changed_by_id | int | YES | NULL | MUL | — |

- `driver_id` → `drivers_driver.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `PROTECT`.

- `sale_id` → `reports_completedsale.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `PROTECT`.

- `sponsor_id` → `accounts_sponsorcompany.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `PROTECT`.

- `status_changed_by_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

Repository declarations (compare with the exported definitions below):

- `catalog_driver_redemption_key_unique`: `UniqueConstraint`; `<UniqueConstraint: fields=('driver', 'idempotency_key') name='catalog_driver_redemption_key_unique'>`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| catalog_driver_redemption_key_unique | Yes | driver_id, idempotency_key | BTREE | YES |
| catalog_redemption_sponsor_id_e76b2513_fk_accounts_ | No | sponsor_id | BTREE | YES |
| catalog_redemption_status_changed_by_id_25d7cfc7_fk_auth_user_id | No | status_changed_by_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |
| sale_id | Yes | sale_id | BTREE | YES |

Exported CHECK constraints:

| Name | Enforced | SQL expression |
| --- | --- | --- |
| catalog_redemption_chk_1 | YES | `` (`total_points` >= 0) `` |
| catalog_redemption_chk_2 | YES | `` (`balance_after` >= 0) `` |

## `catalog_redemptionitem`

Django model: `catalog.RedemptionItem`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| product_name | varchar(200) | NO | NULL | — | — |
| unit_price_usd | decimal(12,2) | NO | NULL | — | — |
| unit_points | bigint unsigned | NO | NULL | — | — |
| quantity | int unsigned | NO | NULL | — | — |
| product_id | bigint | YES | NULL | MUL | — |
| redemption_id | bigint | NO | NULL | MUL | — |

- `product_id` → `catalog_catalogproduct.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

- `redemption_id` → `catalog_redemption.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `PROTECT`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| catalog_redemptionit_product_id_315cde3b_fk_catalog_c | No | product_id | BTREE | YES |
| catalog_redemptionit_redemption_id_d299a12f_fk_catalog_r | No | redemption_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

Exported CHECK constraints:

| Name | Enforced | SQL expression |
| --- | --- | --- |
| catalog_redemptionitem_chk_1 | YES | `` (`unit_points` >= 0) `` |
| catalog_redemptionitem_chk_2 | YES | `` (`quantity` >= 0) `` |

## `django_admin_log`

Django model: `admin.LogEntry`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | int | NO | NULL | PRI | auto_increment |
| action_time | datetime(6) | NO | NULL | — | — |
| object_id | longtext | YES | NULL | — | — |
| object_repr | varchar(200) | NO | NULL | — | — |
| action_flag | smallint unsigned | NO | NULL | — | — |
| change_message | longtext | NO | NULL | — | — |
| content_type_id | int | YES | NULL | MUL | — |
| user_id | int | NO | NULL | MUL | — |

- `content_type_id` → `django_content_type.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

- `user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| django_admin_log_content_type_id_c4bce8eb_fk_django_co | No | content_type_id | BTREE | YES |
| django_admin_log_user_id_c564eba6_fk_auth_user_id | No | user_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

Exported CHECK constraints:

| Name | Enforced | SQL expression |
| --- | --- | --- |
| django_admin_log_chk_1 | YES | `` (`action_flag` >= 0) `` |

## `django_content_type`

Django model: `contenttypes.ContentType`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | int | NO | NULL | PRI | auto_increment |
| app_label | varchar(100) | NO | NULL | MUL | — |
| model | varchar(100) | NO | NULL | — | — |

Repository declarations (compare with the exported definitions below):

- Unique together: `app_label, model` (Django field names).

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| django_content_type_app_label_model_76bd3d3b_uniq | Yes | app_label, model | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `django_migrations`

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| app | varchar(255) | NO | NULL | — | — |
| name | varchar(255) | NO | NULL | — | — |
| applied | datetime(6) | NO | NULL | — | — |

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| PRIMARY | Yes | id | BTREE | YES |

## `django_session`

Django model: `sessions.Session`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| session_key | varchar(40) | NO | NULL | PRI | — |
| session_data | longtext | NO | NULL | — | — |
| expire_date | datetime(6) | NO | NULL | MUL | — |

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| django_session_expire_date_a5c62663 | No | expire_date | BTREE | YES |
| PRIMARY | Yes | session_key | BTREE | YES |

## `drivers_driver`

Django model: `drivers.Driver`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| name | varchar(200) | NO | NULL | — | — |
| user_id | int | NO | NULL | UNI | — |
| profile_picture | varchar(100) | YES | NULL | — | — |
| phone_number | longtext | NO | NULL | — | — |

- `user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| PRIMARY | Yes | id | BTREE | YES |
| user_id | Yes | user_id | BTREE | YES |

## `drivers_drivernote`

Django model: `drivers.DriverNote`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| body | longtext | NO | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| author_id | int | YES | NULL | MUL | — |
| driver_id | bigint | NO | NULL | MUL | — |
| sponsor_id | bigint | NO | NULL | MUL | — |

- `author_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

- `driver_id` → `drivers_driver.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

- `sponsor_id` → `accounts_sponsorcompany.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Repository declarations (compare with the exported definitions below):

- `driver_note_lookup_idx`: index on `sponsor, driver, -created_at`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| driver_note_lookup_idx | No | sponsor_id, driver_id, created_at DESC | BTREE | YES |
| drivers_drivernote_author_id_748936fe_fk_auth_user_id | No | author_id | BTREE | YES |
| drivers_drivernote_driver_id_f78391d2_fk_drivers_driver_id | No | driver_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `drivers_driversponsormembership`

Django model: `drivers.DriverSponsorMembership`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| status | varchar(20) | NO | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| updated_at | datetime(6) | NO | NULL | — | — |
| driver_id | bigint | NO | NULL | MUL | — |
| sponsor_id | bigint | NO | NULL | MUL | — |
| employee_id | varchar(50) | NO | NULL | — | — |
| hire_date | date | YES | NULL | — | — |
| vehicle | varchar(100) | NO | NULL | — | — |

- `driver_id` → `drivers_driver.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

- `sponsor_id` → `accounts_sponsorcompany.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `PROTECT`.

Repository declarations (compare with the exported definitions below):

- `driver_membership_unique_sponsor`: `UniqueConstraint`; `<UniqueConstraint: fields=('driver', 'sponsor') name='driver_membership_unique_sponsor'>`.
- `driver_membership_sponsor_idx`: index on `sponsor, status`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| driver_membership_sponsor_idx | No | sponsor_id, status | BTREE | YES |
| driver_membership_unique_sponsor | Yes | driver_id, sponsor_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `drivers_driverstatuschange`

Django model: `drivers.DriverStatusChange`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| action | varchar(20) | NO | NULL | — | — |
| reason | varchar(500) | NO | NULL | — | — |
| changed_at | datetime(6) | NO | NULL | — | — |
| changed_by_user_id | int | YES | NULL | MUL | — |
| driver_id | bigint | NO | NULL | MUL | — |
| sponsor_id | bigint | NO | NULL | MUL | — |

- `changed_by_user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

- `driver_id` → `drivers_driver.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `PROTECT`.

- `sponsor_id` → `accounts_sponsorcompany.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `PROTECT`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| drivers_driverstatus_changed_by_user_id_be5e8b5a_fk_auth_user | No | changed_by_user_id | BTREE | YES |
| drivers_driverstatus_driver_id_9156bdb0_fk_drivers_d | No | driver_id | BTREE | YES |
| drivers_driverstatus_sponsor_id_96ffcb73_fk_accounts_ | No | sponsor_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

## `drivers_pointtransaction`

Django model: `drivers.PointTransaction`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| point_change | int | NO | NULL | — | — |
| reason | varchar(500) | NO | NULL | — | — |
| changed_at | datetime(6) | NO | NULL | — | — |
| changed_by_user_id | int | YES | NULL | MUL | — |
| driver_id | bigint | NO | NULL | MUL | — |
| sponsor_id | bigint | NO | NULL | MUL | — |
| undone_at | datetime(6) | YES | NULL | — | — |
| undone_by_user_id | int | YES | NULL | MUL | — |

- `changed_by_user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

- `sponsor_id` → `accounts_sponsorcompany.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `PROTECT`.

- `undone_by_user_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

- `driver_id` → `drivers_driver.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `PROTECT`.

Repository declarations (compare with the exported definitions below):

- `point_tx_change_nonzero`: `CheckConstraint`; `<CheckConstraint: condition=(NOT (AND: ('point_change', 0))) name='point_tx_change_nonzero'>`.
- `point_tx_driver_time_idx`: index on `driver, -changed_at`.
- `point_tx_sponsor_time_idx`: index on `sponsor, -changed_at`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| drivers_pointtransac_changed_by_user_id_dc4c4071_fk_auth_user | No | changed_by_user_id | BTREE | YES |
| drivers_pointtransac_undone_by_user_id_47f47bfd_fk_auth_user | No | undone_by_user_id | BTREE | YES |
| point_tx_driver_time_idx | No | driver_id, changed_at DESC | BTREE | YES |
| point_tx_sponsor_time_idx | No | sponsor_id, changed_at DESC | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

Exported CHECK constraints:

| Name | Enforced | SQL expression |
| --- | --- | --- |
| point_tx_change_nonzero | YES | `` (`point_change` <> 0) `` |

## `drivers_recurringpointrule`

Django model: `drivers.RecurringPointRule`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| points | int | NO | NULL | — | — |
| reason | varchar(500) | NO | NULL | — | — |
| frequency | varchar(10) | NO | NULL | — | — |
| is_active | tinyint(1) | NO | NULL | — | — |
| last_run_period | varchar(20) | NO | NULL | — | — |
| last_run_at | datetime(6) | YES | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| created_by_id | int | YES | NULL | MUL | — |
| sponsor_id | bigint | NO | NULL | MUL | — |

- `created_by_id` → `auth_user.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `SET_NULL`.

- `sponsor_id` → `accounts_sponsorcompany.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Repository declarations (compare with the exported definitions below):

- `recurring_rule_points_nonzero`: `CheckConstraint`; `<CheckConstraint: condition=(NOT (AND: ('points', 0))) name='recurring_rule_points_nonzero'>`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| drivers_recurringpoi_created_by_id_9d9c2f12_fk_auth_user | No | created_by_id | BTREE | YES |
| drivers_recurringpoi_sponsor_id_89184e9e_fk_accounts_ | No | sponsor_id | BTREE | YES |
| PRIMARY | Yes | id | BTREE | YES |

Exported CHECK constraints:

| Name | Enforced | SQL expression |
| --- | --- | --- |
| recurring_rule_points_nonzero | YES | `` (`points` <> 0) `` |

## `drivers_sponsorbehavior`

Django model: `drivers.SponsorBehavior`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| kind | varchar(10) | NO | NULL | — | — |
| description | varchar(200) | NO | NULL | — | — |
| point_value | int unsigned | NO | NULL | — | — |
| created_at | datetime(6) | NO | NULL | — | — |
| sponsor_id | bigint | NO | NULL | MUL | — |

- `sponsor_id` → `accounts_sponsorcompany.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `CASCADE`.

Repository declarations (compare with the exported definitions below):

- `sponsor_behavior_unique_description`: `UniqueConstraint`; `<UniqueConstraint: fields=('sponsor', 'kind', 'description') name='sponsor_behavior_unique_description'>`.
- `sponsor_behavior_points_positive`: `CheckConstraint`; `<CheckConstraint: condition=(AND: ('point_value__gte', 1)) name='sponsor_behavior_points_positive'>`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| PRIMARY | Yes | id | BTREE | YES |
| sponsor_behavior_unique_description | Yes | sponsor_id, kind, description | BTREE | YES |

Exported CHECK constraints:

| Name | Enforced | SQL expression |
| --- | --- | --- |
| drivers_sponsorbehavior_chk_1 | YES | `` (`point_value` >= 0) `` |
| sponsor_behavior_points_positive | YES | `` (`point_value` >= 1) `` |

## `reports_completedsale`

Django model: `reports.CompletedSale`.

| Column | MySQL type | Nullable | Default | Key | Extra |
| --- | --- | --- | --- | --- | --- |
| id | bigint | NO | NULL | PRI | auto_increment |
| reference | varchar(100) | NO | NULL | UNI | — |
| gross_amount_usd | decimal(12,2) | NO | NULL | — | — |
| project_share_usd | decimal(14,4) | NO | NULL | — | — |
| completed_at | datetime(6) | NO | NULL | — | — |
| recorded_at | datetime(6) | NO | NULL | — | — |
| driver_id | bigint | NO | NULL | MUL | — |
| sponsor_id | bigint | NO | NULL | MUL | — |
| cancelled_at | datetime(6) | YES | NULL | — | — |

- `sponsor_id` → `accounts_sponsorcompany.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `PROTECT`.

- `driver_id` → `drivers_driver.id`; SQL update `NO ACTION`, delete `NO ACTION`; Django `PROTECT`.

Repository declarations (compare with the exported definitions below):

- `completed_sale_gross_nonnegative`: `CheckConstraint`; `<CheckConstraint: condition=(AND: ('gross_amount_usd__gte', 0)) name='completed_sale_gross_nonnegative'>`.
- `completed_sale_share_nonnegative`: `CheckConstraint`; `<CheckConstraint: condition=(AND: ('project_share_usd__gte', 0)) name='completed_sale_share_nonnegative'>`.
- `sale_sponsor_time_idx`: index on `sponsor, -completed_at`.
- `sale_driver_time_idx`: index on `driver, -completed_at`.

Exported indexes:

| Name | Unique | Columns in order | Type | Visible |
| --- | --- | --- | --- | --- |
| PRIMARY | Yes | id | BTREE | YES |
| reference | Yes | reference | BTREE | YES |
| sale_driver_time_idx | No | driver_id, completed_at DESC | BTREE | YES |
| sale_sponsor_time_idx | No | sponsor_id, completed_at DESC | BTREE | YES |

Exported CHECK constraints:

| Name | Enforced | SQL expression |
| --- | --- | --- |
| completed_sale_gross_nonnegative | YES | `` (`gross_amount_usd` >= 0) `` |
| completed_sale_share_nonnegative | YES | `` (`project_share_usd` >= 0) `` |

## Applied migration history

Timestamps are preserved exactly as exported; the CSV does not specify their timezone.

| App | Migration | Applied |
| --- | --- | --- |
| about_page | 0001_initial | 2026-09-15 23:18:54.916627 |
| about_page | 0002_add_sprint3_release | 2026-10-01 14:28:52.996160 |
| accounts | 0001_initial | 2026-09-17 18:39:34.016163 |
| accounts | 0002_mfa | 2026-09-22 22:46:57.283999 |
| accounts | 0003_loginattempt | 2026-09-23 20:46:11.110019 |
| accounts | 0004_adminimpersonationevent | 2026-10-01 00:45:18.055730 |
| accounts | 0004_mfabackupcode | 2026-09-28 09:15:32.950382 |
| accounts | 0005_merge_admin_impersonation_mfa_backup | 2026-10-01 00:45:18.060906 |
| accounts | 0006_loginattempt_user | 2026-10-06 11:16:45.791905 |
| accounts | 0007_registration_email_verification | 2026-10-06 11:16:45.883810 |
| accounts | 0008_trusteddevice | 2026-10-06 11:16:46.036738 |
| accounts | 0009_accountprofile | 2026-10-06 14:25:04.698846 |
| accounts | 0010_login_throttle_index_admin_reset_event | 2026-10-20 20:58:31.873252 |
| accounts | 0010_mfasettings_pending_phone_number | 2026-10-20 09:04:03.962001 |
| accounts | 0011_driver_notification_preferences | 2026-10-20 09:04:04.126935 |
| accounts | 0011_encrypt_mfa_phone_number | 2026-10-20 20:58:32.008038 |
| accounts | 0012_merge_encrypt_pending_mfa_phone | 2026-10-20 20:58:32.129291 |
| accounts | 0013_impersonation_termination_reason | 2026-10-20 21:11:52.131200 |
| accounts | 0014_sponsor_catalog_rate | 2026-10-22 18:14:15.189305 |
| accounts | 0015_notification | 2026-10-27 11:16:17.044267 |
| accounts | 0016_sponsor_driver_alerts | 2026-10-27 11:16:17.416514 |
| accounts | 0017_password_history | 2026-10-27 11:16:17.564313 |
| accounts | 0018_notification_driver_application | 2026-11-04 18:04:15.179897 |
| accounts | 0019_new_product_alerts | 2026-11-05 14:15:30.016395 |
| accounts | 0020_reward_purchase_notifications | 2026-11-10 11:33:42.490102 |
| accounts | 0021_sponsor_organization_profile | 2026-11-18 11:33:43.101341 |
| accounts | 0022_sponsor_support_contact | 2026-11-19 10:59:30.325179 |
| accounts | 0023_site_support_contact | 2026-11-19 10:59:30.395882 |
| accounts | 0024_sponsor_point_limits | 2026-11-28 14:07:11.869344 |
| accounts | 0025_admin_set_password_event | 2026-11-28 14:07:11.891619 |
| accounts | 0026_view_as_action_event | 2026-11-28 14:07:11.913797 |
| accounts | 0027_password_change_event | 2026-11-29 13:07:03.218520 |
| accounts | 0028_impersonator_role | 2026-11-29 13:07:03.332519 |
| accounts | 0029_sponsor_company_is_active | 2026-11-29 13:07:03.557823 |
| admin | 0001_initial | 2026-09-15 23:18:56.580641 |
| admin | 0002_logentry_remove_auto_add | 2026-09-15 23:18:56.614485 |
| admin | 0003_logentry_add_action_flag_choices | 2026-09-15 23:18:56.645666 |
| auth | 0001_initial | 2026-09-15 23:18:56.266795 |
| auth | 0002_alter_permission_name_max_length | 2026-09-15 23:18:57.007766 |
| auth | 0003_alter_user_email_max_length | 2026-09-15 23:18:57.075043 |
| auth | 0004_alter_user_username_opts | 2026-09-15 23:18:57.107278 |
| auth | 0005_alter_user_last_login_null | 2026-09-15 23:18:57.216959 |
| auth | 0006_require_contenttypes_0002 | 2026-09-15 23:18:57.236188 |
| auth | 0007_alter_validators_add_error_messages | 2026-09-15 23:18:57.269203 |
| auth | 0008_alter_user_username_max_length | 2026-09-15 23:18:57.390204 |
| auth | 0009_alter_user_last_name_max_length | 2026-09-15 23:18:57.514953 |
| auth | 0010_alter_group_name_max_length | 2026-09-15 23:18:57.578761 |
| auth | 0011_update_proxy_permissions | 2026-09-15 23:18:57.677885 |
| auth | 0012_alter_user_first_name_max_length | 2026-09-15 23:18:57.800725 |
| catalog | 0001_initial | 2026-10-22 18:14:15.360532 |
| catalog | 0002_cartitem | 2026-11-05 14:15:30.283328 |
| catalog | 0002_catalogproduct_external_product_id_and_more | 2026-11-05 18:21:22.979180 |
| catalog | 0003_merge_cart_provider | 2026-11-05 18:21:22.984215 |
| catalog | 0003_redemption_redemptionitem | 2026-11-05 18:21:22.412064 |
| catalog | 0004_redemption_balance_after_redemption_idempotency_key_and_more | 2026-11-05 18:21:22.701437 |
| catalog | 0005_merge_provider_redemption | 2026-11-05 18:21:22.991441 |
| catalog | 0006_cancelled_checkout | 2026-11-12 18:37:45.578083 |
| catalog | 0007_catalog_featured_products | 2026-11-28 14:07:12.069184 |
| catalog | 0008_redemption_status | 2026-11-29 13:07:03.876772 |
| contenttypes | 0001_initial | 2026-09-15 23:18:55.030017 |
| contenttypes | 0002_remove_content_type_name | 2026-09-15 23:18:56.889728 |
| drivers | 0001_initial | 2026-09-15 23:18:54.693089 |
| drivers | 0002_aboutinformation | 2026-09-15 23:18:54.782565 |
| drivers | 0003_remove_aboutinformation | 2026-09-15 23:18:57.852261 |
| drivers | 0004_driver_user_sponsor | 2026-09-17 18:39:34.383337 |
| drivers | 0005_driver_profile_picture | 2026-09-21 16:51:42.112764 |
| drivers | 0006_pointtransaction | 2026-10-06 14:47:36.544999 |
| drivers | 0007_driverstatuschange | 2026-10-06 18:47:27.463766 |
| drivers | 0008_driver_phone_number | 2026-10-06 18:47:27.588580 |
| drivers | 0009_encrypt_driver_phone_number | 2026-10-20 20:58:32.268686 |
| drivers | 0010_sponsor_behaviors | 2026-11-10 11:33:42.642393 |
| drivers | 0011_driversponsormembership | 2026-11-19 10:23:41.143524 |
| drivers | 0012_copy_driver_sponsor_to_memberships | 2026-11-19 10:23:41.204964 |
| drivers | 0013_remove_driver_sponsor_status | 2026-11-19 10:23:41.447636 |
| drivers | 0014_sponsor_driver_details | 2026-11-28 11:39:59.262149 |
| drivers | 0015_point_transaction_undo | 2026-11-28 11:39:59.543646 |
| drivers | 0016_driver_notes | 2026-11-28 11:39:59.898775 |
| drivers | 0017_recurring_point_rule | 2026-11-29 13:07:04.134882 |
| reports | 0001_initial | 2026-10-29 15:42:59.895838 |
| reports | 0002_completedsale_cancelled_at | 2026-11-29 13:07:04.195955 |
| sessions | 0001_initial | 2026-09-15 23:18:57.968232 |
## Refreshing this snapshot

Run the read-only queries in [export_schema.sql](database/export_schema.sql) in Workbench.
Export all six results using the filenames specified in that SQL file into `docs/database/`.
Then, from the repository root, using a Python environment with backend dependencies:

```text
python scripts/update_database_docs.py --review-date YYYY-MM-DD
```

The script uses isolated Django settings and model metadata; it does not load your .env, access AWS, or open a database connection.
