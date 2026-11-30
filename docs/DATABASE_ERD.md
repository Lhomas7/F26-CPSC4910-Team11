# Good Driver Incentive Program Database ERD

**Team:** 11

**Database:** `Team11_DB`

**Last reviewed:** November 29, 2026

The database contains 42 tables, 272 columns, and 57 foreign-key relationships.
The diagram includes application tables and Django's authentication, permissions,
administration, session, and migration tables.

## Diagram key

- `PK`: primary key.
- `FK`: foreign key.
- `UK`: single-column unique key. Composite unique keys are listed in the [data dictionary](DATABASE_DICTIONARY.md).
- `nullable`: the column accepts SQL `NULL`.
- Crow's-foot symbols show relationship cardinality; line labels identify the foreign-key columns.
- Quoted field annotations give the MySQL type, including length, precision, and unsigned attributes.

## Complete physical database

```mermaid
erDiagram
    about_page_aboutpagerelease {
        bigint id PK "bigint"
        smallint team_number "smallint unsigned"
        varchar version_number UK "varchar(30)"
        date release_date "date"
        varchar product_name "varchar(100)"
        longtext product_description "longtext"
        datetime created_at "datetime(6)"
        datetime updated_at "datetime(6)"
    }
    accounts_accountprofile {
        bigint id PK "bigint"
        varchar profile_picture "varchar(100); nullable"
        int user_id FK, UK "int"
    }
    accounts_adminimpersonationevent {
        bigint id PK "bigint"
        varchar target_role "varchar(10)"
        varchar action "varchar(10)"
        char ip_address "char(39); nullable"
        datetime created_at "datetime(6)"
        int admin_id FK "int; nullable"
        int target_id FK "int; nullable"
        varchar reason "varchar(64)"
        varchar impersonator_role "varchar(10)"
    }
    accounts_adminpasswordresetevent {
        bigint id PK "bigint"
        varchar action "varchar(12)"
        char ip_address "char(39); nullable"
        datetime created_at "datetime(6)"
        int requested_by_id FK "int; nullable"
        int target_id FK "int; nullable"
    }
    accounts_drivernotificationpreferences {
        bigint id PK "bigint"
        tinyint points_added_enabled "tinyint(1)"
        tinyint points_removed_enabled "tinyint(1)"
        tinyint email_enabled "tinyint(1)"
        tinyint sms_enabled "tinyint(1)"
        datetime updated_at "datetime(6)"
        bigint driver_id FK, UK "bigint"
        tinyint new_products_enabled "tinyint(1)"
        tinyint reward_purchase_enabled "tinyint(1)"
    }
    accounts_loginattempt {
        bigint id PK "bigint"
        varchar username "varchar(150)"
        datetime timestamp "datetime(6)"
        tinyint successful "tinyint(1)"
        int user_id FK "int; nullable"
    }
    accounts_mfabackupcode {
        bigint id PK "bigint"
        varchar code_hash "varchar(128)"
        datetime created_at "datetime(6)"
        datetime used_at "datetime(6); nullable"
        int user_id FK "int"
    }
    accounts_mfacode {
        bigint id PK "bigint"
        varchar purpose "varchar(10)"
        varchar method "varchar(10)"
        varchar code_hash "varchar(128)"
        datetime created_at "datetime(6)"
        datetime expires_at "datetime(6)"
        smallint attempts "smallint unsigned"
        tinyint used "tinyint(1)"
        int user_id FK "int"
    }
    accounts_mfasettings {
        bigint id PK "bigint"
        longblob totp_secret_encrypted "longblob; nullable"
        tinyint totp_enabled "tinyint(1)"
        tinyint email_enabled "tinyint(1)"
        tinyint sms_enabled "tinyint(1)"
        longtext phone_number "longtext; nullable"
        datetime created_at "datetime(6)"
        datetime updated_at "datetime(6)"
        int user_id FK, UK "int"
        longtext pending_phone_number "longtext; nullable"
    }
    accounts_notification {
        bigint id PK "bigint"
        varchar category "varchar(20)"
        varchar message "varchar(1000)"
        tinyint read "tinyint(1)"
        datetime created_at "datetime(6)"
        int user_id FK "int"
    }
    accounts_passwordchangeevent {
        bigint id PK "bigint"
        varchar username "varchar(150)"
        varchar change_type "varchar(20)"
        char ip_address "char(39); nullable"
        datetime created_at "datetime(6)"
        int changed_by_id FK "int; nullable"
        int user_id FK "int; nullable"
    }
    accounts_passwordhistory {
        bigint id PK "bigint"
        varchar password_hash "varchar(128)"
        datetime created_at "datetime(6)"
        int user_id FK "int"
    }
    accounts_registrationemailcode {
        bigint id PK "bigint"
        varchar email "varchar(254)"
        varchar code_hash "varchar(128)"
        datetime created_at "datetime(6)"
        datetime expires_at "datetime(6)"
        smallint attempts "smallint unsigned"
        tinyint used "tinyint(1)"
    }
    accounts_registrationsettings {
        bigint id PK "bigint"
        tinyint email_verification_required "tinyint(1)"
        datetime updated_at "datetime(6)"
        varchar support_email "varchar(254)"
        varchar support_phone "varchar(16)"
    }
    accounts_sponsoraccount {
        bigint id PK "bigint"
        datetime created_at "datetime(6)"
        int user_id FK, UK "int"
        bigint company_id FK "bigint"
    }
    accounts_sponsorcompany {
        bigint id PK "bigint"
        varchar name UK "varchar(200)"
        datetime created_at "datetime(6)"
        tinyint driver_mfa_required "tinyint(1)"
        int points_per_dollar "int unsigned"
        varchar contact_email "varchar(254)"
        varchar contact_phone "varchar(16)"
        longtext description "longtext"
        varchar website "varchar(200)"
        varchar support_contact_name "varchar(100)"
        varchar support_email "varchar(254)"
        varchar support_hours "varchar(200)"
        varchar support_phone "varchar(16)"
        int max_points_per_transaction "int unsigned; nullable"
        int min_points_per_transaction "int unsigned; nullable"
        tinyint is_active "tinyint(1)"
    }
    accounts_sponsordriveralert {
        bigint id PK "bigint"
        tinyint on_points_added "tinyint(1)"
        tinyint on_points_removed "tinyint(1)"
        datetime updated_at "datetime(6)"
        bigint driver_id FK "bigint"
        bigint sponsor_account_id FK "bigint"
    }
    accounts_sponsornotificationpreferences {
        bigint id PK "bigint"
        tinyint email_enabled "tinyint(1)"
        datetime updated_at "datetime(6)"
        bigint sponsor_account_id FK, UK "bigint"
    }
    accounts_trusteddevice {
        bigint id PK "bigint"
        varchar token_hash "varchar(64)"
        datetime created_at "datetime(6)"
        datetime last_used_at "datetime(6)"
        int user_id FK "int"
    }
    auth_group {
        int id PK "int"
        varchar name UK "varchar(150)"
    }
    auth_group_permissions {
        bigint id PK "bigint"
        int group_id FK "int"
        int permission_id FK "int"
    }
    auth_permission {
        int id PK "int"
        varchar name "varchar(255)"
        int content_type_id FK "int"
        varchar codename "varchar(100)"
    }
    auth_user {
        int id PK "int"
        varchar password "varchar(128)"
        datetime last_login "datetime(6); nullable"
        tinyint is_superuser "tinyint(1)"
        varchar username UK "varchar(150)"
        varchar first_name "varchar(150)"
        varchar last_name "varchar(150)"
        varchar email "varchar(254)"
        tinyint is_staff "tinyint(1)"
        tinyint is_active "tinyint(1)"
        datetime date_joined "datetime(6)"
    }
    auth_user_groups {
        bigint id PK "bigint"
        int user_id FK "int"
        int group_id FK "int"
    }
    auth_user_user_permissions {
        bigint id PK "bigint"
        int user_id FK "int"
        int permission_id FK "int"
    }
    catalog_cancelledcheckout {
        bigint id PK "bigint"
        char idempotency_key "char(32)"
        datetime cancelled_at "datetime(6)"
        bigint driver_id FK "bigint"
    }
    catalog_cartitem {
        bigint id PK "bigint"
        datetime added_at "datetime(6)"
        bigint driver_id FK "bigint"
        bigint product_id FK "bigint"
    }
    catalog_catalogproduct {
        bigint id PK "bigint"
        varchar name "varchar(200)"
        longtext description "longtext"
        varchar image_url "varchar(2048)"
        decimal price_usd "decimal(12,2)"
        tinyint is_available "tinyint(1)"
        datetime created_at "datetime(6)"
        datetime updated_at "datetime(6)"
        bigint sponsor_id FK "bigint"
        varchar external_product_id "varchar(255); nullable"
        datetime last_synced_at "datetime(6); nullable"
        varchar provider "varchar(100); nullable"
        tinyint is_featured "tinyint(1)"
    }
    catalog_redemption {
        bigint id PK "bigint"
        bigint total_points "bigint unsigned"
        datetime completed_at "datetime(6)"
        bigint driver_id FK "bigint"
        bigint sale_id FK, UK "bigint"
        bigint sponsor_id FK "bigint"
        bigint balance_after "bigint unsigned; nullable"
        char idempotency_key "char(32); nullable"
        varchar status "varchar(10)"
        datetime status_changed_at "datetime(6); nullable"
        int status_changed_by_id FK "int; nullable"
    }
    catalog_redemptionitem {
        bigint id PK "bigint"
        varchar product_name "varchar(200)"
        decimal unit_price_usd "decimal(12,2)"
        bigint unit_points "bigint unsigned"
        int quantity "int unsigned"
        bigint product_id FK "bigint; nullable"
        bigint redemption_id FK "bigint"
    }
    django_admin_log {
        int id PK "int"
        datetime action_time "datetime(6)"
        longtext object_id "longtext; nullable"
        varchar object_repr "varchar(200)"
        smallint action_flag "smallint unsigned"
        longtext change_message "longtext"
        int content_type_id FK "int; nullable"
        int user_id FK "int"
    }
    django_content_type {
        int id PK "int"
        varchar app_label "varchar(100)"
        varchar model "varchar(100)"
    }
    django_migrations {
        bigint id PK "bigint"
        varchar app "varchar(255)"
        varchar name "varchar(255)"
        datetime applied "datetime(6)"
    }
    django_session {
        varchar session_key PK "varchar(40)"
        longtext session_data "longtext"
        datetime expire_date "datetime(6)"
    }
    drivers_driver {
        bigint id PK "bigint"
        varchar name "varchar(200)"
        int user_id FK, UK "int"
        varchar profile_picture "varchar(100); nullable"
        longtext phone_number "longtext"
    }
    drivers_drivernote {
        bigint id PK "bigint"
        longtext body "longtext"
        datetime created_at "datetime(6)"
        int author_id FK "int; nullable"
        bigint driver_id FK "bigint"
        bigint sponsor_id FK "bigint"
    }
    drivers_driversponsormembership {
        bigint id PK "bigint"
        varchar status "varchar(20)"
        datetime created_at "datetime(6)"
        datetime updated_at "datetime(6)"
        bigint driver_id FK "bigint"
        bigint sponsor_id FK "bigint"
        varchar employee_id "varchar(50)"
        date hire_date "date; nullable"
        varchar vehicle "varchar(100)"
    }
    drivers_driverstatuschange {
        bigint id PK "bigint"
        varchar action "varchar(20)"
        varchar reason "varchar(500)"
        datetime changed_at "datetime(6)"
        int changed_by_user_id FK "int; nullable"
        bigint driver_id FK "bigint"
        bigint sponsor_id FK "bigint"
    }
    drivers_pointtransaction {
        bigint id PK "bigint"
        int point_change "int"
        varchar reason "varchar(500)"
        datetime changed_at "datetime(6)"
        int changed_by_user_id FK "int; nullable"
        bigint driver_id FK "bigint"
        bigint sponsor_id FK "bigint"
        datetime undone_at "datetime(6); nullable"
        int undone_by_user_id FK "int; nullable"
    }
    drivers_recurringpointrule {
        bigint id PK "bigint"
        int points "int"
        varchar reason "varchar(500)"
        varchar frequency "varchar(10)"
        tinyint is_active "tinyint(1)"
        varchar last_run_period "varchar(20)"
        datetime last_run_at "datetime(6); nullable"
        datetime created_at "datetime(6)"
        int created_by_id FK "int; nullable"
        bigint sponsor_id FK "bigint"
    }
    drivers_sponsorbehavior {
        bigint id PK "bigint"
        varchar kind "varchar(10)"
        varchar description "varchar(200)"
        int point_value "int unsigned"
        datetime created_at "datetime(6)"
        bigint sponsor_id FK "bigint"
    }
    reports_completedsale {
        bigint id PK "bigint"
        varchar reference UK "varchar(100)"
        decimal gross_amount_usd "decimal(12,2)"
        decimal project_share_usd "decimal(14,4)"
        datetime completed_at "datetime(6)"
        datetime recorded_at "datetime(6)"
        bigint driver_id FK "bigint"
        bigint sponsor_id FK "bigint"
        datetime cancelled_at "datetime(6); nullable"
    }
    auth_user ||--o| accounts_accountprofile : user_id
    auth_user |o--o{ accounts_adminimpersonationevent : admin_id
    auth_user |o--o{ accounts_adminimpersonationevent : target_id
    auth_user |o--o{ accounts_adminpasswordresetevent : requested_by_id
    auth_user |o--o{ accounts_adminpasswordresetevent : target_id
    drivers_driver ||--o| accounts_drivernotificationpreferences : driver_id
    auth_user |o--o{ accounts_loginattempt : user_id
    auth_user ||--o{ accounts_mfabackupcode : user_id
    auth_user ||--o{ accounts_mfacode : user_id
    auth_user ||--o| accounts_mfasettings : user_id
    auth_user ||--o{ accounts_notification : user_id
    auth_user |o--o{ accounts_passwordchangeevent : changed_by_id
    auth_user |o--o{ accounts_passwordchangeevent : user_id
    auth_user ||--o{ accounts_passwordhistory : user_id
    accounts_sponsorcompany ||--o{ accounts_sponsoraccount : company_id
    auth_user ||--o| accounts_sponsoraccount : user_id
    drivers_driver ||--o{ accounts_sponsordriveralert : driver_id
    accounts_sponsoraccount ||--o{ accounts_sponsordriveralert : sponsor_account_id
    accounts_sponsoraccount ||--o| accounts_sponsornotificationpreferences : sponsor_account_id
    auth_user ||--o{ accounts_trusteddevice : user_id
    auth_permission ||--o{ auth_group_permissions : permission_id
    auth_group ||--o{ auth_group_permissions : group_id
    django_content_type ||--o{ auth_permission : content_type_id
    auth_group ||--o{ auth_user_groups : group_id
    auth_user ||--o{ auth_user_groups : user_id
    auth_permission ||--o{ auth_user_user_permissions : permission_id
    auth_user ||--o{ auth_user_user_permissions : user_id
    drivers_driver ||--o{ catalog_cancelledcheckout : driver_id
    drivers_driver ||--o{ catalog_cartitem : driver_id
    catalog_catalogproduct ||--o{ catalog_cartitem : product_id
    accounts_sponsorcompany ||--o{ catalog_catalogproduct : sponsor_id
    drivers_driver ||--o{ catalog_redemption : driver_id
    reports_completedsale ||--o| catalog_redemption : sale_id
    accounts_sponsorcompany ||--o{ catalog_redemption : sponsor_id
    auth_user |o--o{ catalog_redemption : status_changed_by_id
    catalog_catalogproduct |o--o{ catalog_redemptionitem : product_id
    catalog_redemption ||--o{ catalog_redemptionitem : redemption_id
    django_content_type |o--o{ django_admin_log : content_type_id
    auth_user ||--o{ django_admin_log : user_id
    auth_user ||--o| drivers_driver : user_id
    auth_user |o--o{ drivers_drivernote : author_id
    drivers_driver ||--o{ drivers_drivernote : driver_id
    accounts_sponsorcompany ||--o{ drivers_drivernote : sponsor_id
    drivers_driver ||--o{ drivers_driversponsormembership : driver_id
    accounts_sponsorcompany ||--o{ drivers_driversponsormembership : sponsor_id
    auth_user |o--o{ drivers_driverstatuschange : changed_by_user_id
    drivers_driver ||--o{ drivers_driverstatuschange : driver_id
    accounts_sponsorcompany ||--o{ drivers_driverstatuschange : sponsor_id
    auth_user |o--o{ drivers_pointtransaction : changed_by_user_id
    accounts_sponsorcompany ||--o{ drivers_pointtransaction : sponsor_id
    auth_user |o--o{ drivers_pointtransaction : undone_by_user_id
    drivers_driver ||--o{ drivers_pointtransaction : driver_id
    auth_user |o--o{ drivers_recurringpointrule : created_by_id
    accounts_sponsorcompany ||--o{ drivers_recurringpointrule : sponsor_id
    accounts_sponsorcompany ||--o{ drivers_sponsorbehavior : sponsor_id
    accounts_sponsorcompany ||--o{ reports_completedsale : sponsor_id
    drivers_driver ||--o{ reports_completedsale : driver_id
```

## Database areas

| Area | Tables |
| --- | --- |
| Identity and security | `auth_user`, `accounts_accountprofile`, MFA, password, registration, trusted-device and login tables |
| Organizations and enrollment | `accounts_sponsorcompany`, `accounts_sponsoraccount`, `drivers_driver`, `drivers_driversponsormembership` |
| Driver operations and points | Driver notes, status changes, point transactions, sponsor behaviors, recurring rules |
| Catalog, checkout and reporting | Products, cart items, cancelled checkouts, redemptions, redemption items, completed sales |
| Notifications | Notifications, driver/sponsor preferences, sponsor-driver alerts |
| Django infrastructure | Auth permission/group join tables, content types, admin log, sessions, migrations |

Reports and invoices are derived views of completed sales/redemptions, not additional physical tables.
