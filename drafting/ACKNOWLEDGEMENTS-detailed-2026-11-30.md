# Acknowledgements

Good Driver Incentive Program

Academic Technical Debt — CPSC 4910 Team 11

Clemson University, Fall 2026

## Repository contributors

### Kylie Gilbert ([@KylieKat17](https://github.com/KylieKat17))

**UI/UX & Frontend Development · Full-Stack Development · Technical Documentation**

Developed the application's visual design, responsive shell, navigation, account
menu, and role-specific Home dashboards. Built shared components, theme-aware
styles, icons, loading and error states, and the illustrated asset library and
playground, including CSS vehicle animations and login-error sequences.
Reorganized frontend features and shared components, split backend routes,
serializers, views, and tests by responsibility, and standardized import paths.

Implemented the database-backed About page, profile and account-management
features, administrator user-management interfaces, and the initial audited
Administrator View-As workflow. Refined View-As confirmation, identity
indicators, eligibility checks, session termination, stale-request protection,
and safe return navigation. Developed the point-transaction ledger, atomic
Sponsor awards and deductions, enrollment-history records, and Sponsor Driver
directory/detail workflows with organization-aware permissions and validation.

Built Sponsor catalog management and Driver reward browsing, including product
creation, availability, point-cost calculation, and affordability displays.
Implemented external-provider import and refresh, server-reviewed checkout,
transactional redemption snapshots, idempotent purchase handling, and recovery
from uncertain checkout results, integrating with the existing Driver cart.
Added Driver and Sponsor purchase-history views and receipts, completed-sale
reporting with the exact project share, Administrator sales reports, and CSV,
Excel, PDF, and HTML exports.

Created the cross-platform development launcher, environment diagnostics,
offline demo-data setup, guarded SQLite backup/restore commands, migration
upgrade checks, MySQL compatibility coverage, and tracked-file protections.
Wrote and maintained setup instructions, architecture documentation, the ERD and
data dictionary, Git/release guidelines, linting standards, and QA/closeout
checklists. Added backend and frontend regression tests across these features
and resolved integration and CI compatibility issues.

Selected PRs: [responsive UI and shared components (#24)](https://github.com/Lhomas7/F26-CPSC4910-Team11/pull/24),
[points and Driver management (#26)](https://github.com/Lhomas7/F26-CPSC4910-Team11/pull/26),
[View-As security (#34)](https://github.com/Lhomas7/F26-CPSC4910-Team11/pull/34),
[local development tooling (#35)](https://github.com/Lhomas7/F26-CPSC4910-Team11/pull/35),
[catalog and checkout integration (#43)](https://github.com/Lhomas7/F26-CPSC4910-Team11/pull/43),
and [purchase history and exports (#45)](https://github.com/Lhomas7/F26-CPSC4910-Team11/pull/45).

### Ian Rayburn ([@ianray9](https://github.com/ianray9))

**Full-Stack Development · Application Security · Deployment & Integration**

Implemented the initial login and account-authentication functionality and
Sponsor link-driver endpoints. Built MFA enrollment and sign-in flows using
authenticator, email, and SMS methods, then added role-based MFA requirements
and backup codes. Developed optional email verification for registration,
sign-in history, device checks, password-policy presentation, session timeouts,
logout behavior, credential redaction, and password-security refinements.

Built the Driver cart APIs and interface, add-to-cart and checkout flows, clear
cart controls, affordability and availability checks, and itemized purchase
confirmations. Developed shared notification delivery and interfaces, Driver
notification preferences, Sponsor per-driver alerts, and notifications for
point changes, new rewards, enrollment events, and purchases.

Implemented multi-sponsor Driver memberships, sponsor switching and application
flows, and Sponsor-scoped cart, catalog, and point behavior. Expanded Sponsor
tools with organization and team management, contact information, Driver
details and notes, point limits, adjustment undo, recurring awards, and bulk
adjustments. Added catalog search, availability filters, and featured products;
extended View-As to supported Driver and Sponsor operations; and developed
audit reports, point-tracking reports, itemized invoices, purchase-status and
cancellation flows, and additional Administrator controls. Added role-specific
help content and refined Home-page actions and activity summaries.

Established Docker and Caddy deployment configuration and GitHub Actions for
backend/frontend checks, secret scanning, and EC2 deployment. Resolved early
deployment and static-serving issues, configured the public domain and HTTPS,
and maintained deployment integration as features changed. Contributed backend
and frontend tests, macOS verification, PR reviews, and integration of team
branches.

Selected PRs: [deployment pipeline (#6)](https://github.com/Lhomas7/F26-CPSC4910-Team11/pull/6),
[MFA hardening (#16)](https://github.com/Lhomas7/F26-CPSC4910-Team11/pull/16),
[account and session security (#22)](https://github.com/Lhomas7/F26-CPSC4910-Team11/pull/22),
[Driver cart (#42)](https://github.com/Lhomas7/F26-CPSC4910-Team11/pull/42),
[multi-sponsor workflows (#47)](https://github.com/Lhomas7/F26-CPSC4910-Team11/pull/47),
and [later application features (#51)](https://github.com/Lhomas7/F26-CPSC4910-Team11/pull/51).

### Landon Thomas ([@Lhomas7](https://github.com/Lhomas7))

**Penetration Testing & Security Assessment · Backend Security Development · AWS & Deployment**

Prepared the penetration-test specification and conducted an authorized security
assessment of the development application. Used Nmap for network reconnaissance
and curl for direct API testing of authentication boundaries, registration and
password validation, HTTP method restrictions, and security response headers.
Produced the penetration-test report with supporting evidence, findings,
severity assessments, remediation recommendations, testing limitations, and
follow-up and retest requirements.

Developed password-reset workflows, login-attempt auditing, password protections,
login throttling, administrator reset controls, and encryption of sensitive
account data. Implemented AWS Secrets Manager loading, production configuration,
and deployment documentation, with supporting APIs, frontend flows, and tests.
Also contributed sponsor/driver notifications and reporting updates.

### Stephanie Justus ([@sajustu](https://github.com/sajustu))

**Initial Project Setup · Early Backend & Frontend Development**

Established the initial Django backend and React frontend structure. Added early
Driver models, serializers, views, and URL routing, configured application
dependencies and middleware, and documented the initial setup and launch steps.

## Course

Developed for CPSC 4910 at Clemson University under Roger Van Scoy. The course
provided the Good Driver Incentive Program assignment and its required
specifications. The repository contains the team's implementation of that
assignment.

## Clemson University policy references

Clemson University's [Intellectual Property Policy, Section 3.1.8 — Student
Ownership Exception](https://clemsonpub.cfmnetwork.com/B.aspx?BookId=13697)
addresses ownership of student coursework:

| Section | Subject |
| --- | --- |
| 3.1.8.1 | Student ownership of copyright in coursework, including work created using university facilities, subject to the listed exceptions. |
| 3.1.8.1.1 | Written student permission for instructor use or distribution beyond the course in which the work was submitted. |
| 3.1.8.1.2 | Presumed joint ownership of group class projects unless a prior written agreement provides otherwise. |
| 3.1.8.1.3.1–3.1.8.1.3.4 | Exceptions involving compensated university services, sponsored work, rights-assignment agreements, and university or contracted third-party background IP. |

These references explain the academic ownership context; they do not grant
permission to reuse university-owned materials or change the project's license.

Clemson's [Undergraduate Academic Integrity resources](https://www.clemson.edu/undergraduate-learning/resources/academic-integrity/)
provide the university's guidance and links to its academic-integrity policy.
Permission to use software does not establish permission to submit it for a
course assignment.

## Third-party material and dependencies

Country dialing-code data in `frontend/src/data/countryCodes.js` is derived from
`chintanjoshi01/country-code-data`. Its copyright and MIT license are preserved
in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

The application uses third-party libraries and services, including Django,
Django REST Framework, React, MySQL, and AWS. Each dependency or service remains
subject to its own license or terms. Acknowledgement does not imply endorsement
by the listed projects, providers, university, or instructor.

## Licensing

Contributor and course credits do not grant reuse permissions or transfer
ownership. See [LICENSE](LICENSE) for the project's default license and
[NOTICE.md](NOTICE.md) for its scope and separately granted permissions.
