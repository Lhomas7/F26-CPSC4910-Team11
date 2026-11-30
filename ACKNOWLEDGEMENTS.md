# Acknowledgements

Good Driver Incentive Program

Academic Technical Debt — CPSC 4910 Team 11

Clemson University, Fall 2026

## Repository contributors

These summaries describe each contributor's areas of work. Several features
were developed, extended, or reviewed collaboratively.

### Kylie Gilbert ([@KylieKat17](https://github.com/KylieKat17))

**UI/UX & Frontend Lead · Full-Stack Development · Technical Documentation**

Developed the visual design, responsive layouts, shared components, role-specific
dashboards, and CSS illustration and animation library. Implemented About and
account-management features, audited Administrator View-As, point adjustments,
Sponsor Driver workflows, catalog management and provider integration, reviewed
checkout and purchase recovery, purchase history, and sales reports and exports,
including supporting Django APIs, database models, permissions, and tests.

Reorganized frontend and backend modules and created cross-platform development
commands, offline setup, demo-data and database-recovery tooling, and migration
and MySQL compatibility checks. Maintained setup instructions, architecture and
schema documentation, the ERD and data dictionary, Git/release guidelines,
linting standards, and feature QA documentation.

### Ian Rayburn ([@ianray9](https://github.com/ianray9))

**Full-Stack Development · Application Security · Deployment & Integration**

Developed login, MFA enrollment and sign-in, email verification, device checks,
session controls, and password-security features. Built Driver cart and checkout
features, purchase confirmations, shared notifications and preferences, and
multi-sponsor membership and switching workflows. Expanded Sponsor and
Administrator tools with organization management, recurring and bulk point
adjustments, audit and point reports, invoices, purchase-status controls, and
role-specific help content.

Established Docker and Caddy configuration and GitHub Actions for automated
checks, secret scanning, and EC2 deployment. Configured the public domain and
HTTPS, resolved deployment and static-serving issues, and maintained deployment
integration. Contributed backend and frontend tests, macOS verification,
PR reviews, and integration of team branches.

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
