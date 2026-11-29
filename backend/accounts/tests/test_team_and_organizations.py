"""Sponsor team management, admin organization management, and admin approvals."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from catalog.models import CatalogProduct
from drivers.models import DriverSponsorMembership, DriverStatusChange, PointTransaction
from drivers.testing import create_driver

from ..models import PasswordChangeEvent, SponsorAccount, SponsorCompany
from .common import InlineThread, enroll_totp

PASSWORD = 'Sponsor-Pass-123!'


class TeamFixtures(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.alpha = SponsorCompany.objects.create(name='Alpha Logistics')
        cls.beta = SponsorCompany.objects.create(name='Beta Transit')
        cls.sponsor = User.objects.create_user(
            username='alpha.sponsor', password=PASSWORD, email='lead@alpha.test'
        )
        SponsorAccount.objects.create(user=cls.sponsor, company=cls.alpha)
        enroll_totp(cls.sponsor)
        cls.teammate = User.objects.create_user(
            username='alpha.mate', first_name='Sam', last_name='Mate', email='sam@alpha.test'
        )
        SponsorAccount.objects.create(user=cls.teammate, company=cls.alpha)
        cls.outsider = User.objects.create_user(username='beta.sponsor', email='b@beta.test')
        SponsorAccount.objects.create(user=cls.outsider, company=cls.beta)
        cls.admin = User.objects.create_user(username='site.admin', is_staff=True)
        enroll_totp(cls.admin)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
@patch('accounts.services.bulk_upload.Thread', InlineThread)
class SponsorTeamCreateTests(TeamFixtures):
    url = reverse('accounts:sponsor-team')

    def setUp(self):
        self.client.force_authenticate(self.sponsor)

    def post(self, **fields):
        payload = {
            'first_name': 'Riley',
            'last_name': 'New',
            'email': 'Riley.New@Alpha.test',
            'current_password': PASSWORD,
            **fields,
        }
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(self.url, payload, format='json')

    def test_adds_a_teammate_and_emails_an_invitation(self):
        response = self.post()

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        member = get_user_model().objects.get(pk=response.data['id'])
        self.assertEqual(member.sponsor_account.company, self.alpha)
        self.assertEqual(member.email, 'riley.new@alpha.test')
        self.assertEqual((member.first_name, member.last_name), ('Riley', 'New'))
        self.assertFalse(response.data['is_self'])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['riley.new@alpha.test'])
        self.assertIn('Alpha Logistics added you', mail.outbox[0].body)
        self.assertTrue(
            PasswordChangeEvent.objects.filter(
                user=member, change_type=PasswordChangeEvent.INVITE_CREATED, changed_by=self.sponsor
            ).exists()
        )

    def test_rejects_an_email_already_in_use(self):
        response = self.post(email='SAM@alpha.test')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', response.data)
        self.assertEqual(len(mail.outbox), 0)

    def test_needs_the_current_password(self):
        response = self.post(current_password='wrong')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(get_user_model().objects.filter(email='riley.new@alpha.test').exists())

    def test_requires_names_and_a_valid_email(self):
        for fields in ({'first_name': ''}, {'last_name': ''}, {'email': 'not-an-email'}):
            with self.subTest(fields=fields):
                self.assertEqual(self.post(**fields).status_code, status.HTTP_400_BAD_REQUEST)

    def test_drivers_and_admins_cannot_add_sponsor_users(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.post().status_code, status.HTTP_403_FORBIDDEN)


class SponsorTeamEditTests(TeamFixtures):
    def url(self, user):
        return reverse('accounts:sponsor-team-member', args=[user.pk])

    def setUp(self):
        self.client.force_authenticate(self.sponsor)

    def test_edits_a_teammates_name_without_a_password(self):
        response = self.client.patch(
            self.url(self.teammate), {'first_name': 'Samantha'}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data['first_name'], 'Samantha')
        self.teammate.refresh_from_db()
        self.assertEqual(self.teammate.first_name, 'Samantha')

    def test_changing_an_email_needs_the_password_and_must_be_unused(self):
        url = self.url(self.teammate)

        no_password = self.client.patch(url, {'email': 'new@alpha.test'}, format='json')
        self.assertEqual(no_password.status_code, status.HTTP_400_BAD_REQUEST)
        taken = self.client.patch(
            url, {'email': 'LEAD@alpha.test', 'current_password': PASSWORD}, format='json'
        )
        self.assertIn('email', taken.data)
        changed = self.client.patch(
            url, {'email': 'new@alpha.test', 'current_password': PASSWORD}, format='json'
        )
        self.assertEqual(changed.status_code, status.HTTP_200_OK, changed.data)
        self.teammate.refresh_from_db()
        self.assertEqual(self.teammate.email, 'new@alpha.test')

    def test_an_empty_change_is_refused(self):
        response = self.client.patch(self.url(self.teammate), {}, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_edit_another_organizations_sponsor(self):
        response = self.client.patch(self.url(self.outsider), {'first_name': 'X'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)


class AdminOrganizationTests(TeamFixtures):
    list_url = reverse('accounts:admin-sponsor-company-list')

    def detail_url(self, company):
        return reverse('accounts:admin-sponsor-company-detail', args=[company.pk])

    def setUp(self):
        self.client.force_authenticate(self.admin)

    def test_creates_an_organization_with_its_settings(self):
        response = self.client.post(
            self.list_url,
            {
                'name': '  Gamma   Freight ',
                'points_per_dollar': 50,
                'min_points_per_transaction': 5,
                'max_points_per_transaction': 500,
                'contact_email': 'Hello@Gamma.test',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        company = SponsorCompany.objects.get(pk=response.data['id'])
        self.assertEqual(company.name, 'Gamma Freight')
        self.assertEqual(company.points_per_dollar, 50)
        self.assertEqual(company.contact_email, 'hello@gamma.test')
        self.assertTrue(company.is_active)
        self.assertEqual((response.data['sponsor_count'], response.data['driver_count']), (0, 0))

    def test_validation(self):
        for payload, field in (
            ({'name': 'alpha logistics'}, 'name'),
            ({'name': ''}, 'name'),
            ({'name': 'Delta', 'points_per_dollar': 0}, 'points_per_dollar'),
            (
                {
                    'name': 'Delta',
                    'min_points_per_transaction': 10,
                    'max_points_per_transaction': 5,
                },
                'max_points_per_transaction',
            ),
        ):
            with self.subTest(payload=payload):
                response = self.client.post(self.list_url, payload, format='json')
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertIn(field, response.data)

    def test_lists_short_and_detailed_forms(self):
        short = self.client.get(self.list_url)
        self.assertEqual(
            short.data[0], {'id': self.alpha.pk, 'name': 'Alpha Logistics', 'is_active': True}
        )
        detailed = self.client.get(self.list_url, {'detail': '1'})
        alpha = next(row for row in detailed.data if row['id'] == self.alpha.pk)
        self.assertEqual(alpha['sponsor_count'], 2)

    def test_edits_an_organization(self):
        response = self.client.patch(
            self.detail_url(self.alpha), {'points_per_dollar': 250}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.alpha.refresh_from_db()
        self.assertEqual(self.alpha.points_per_dollar, 250)
        self.assertEqual(self.alpha.name, 'Alpha Logistics')

    def test_only_administrators(self):
        self.client.force_authenticate(self.sponsor)
        self.assertEqual(self.client.get(self.list_url).status_code, status.HTTP_403_FORBIDDEN)
        response = self.client.patch(self.detail_url(self.beta), {'is_active': False})
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class DeactivatedOrganizationTests(TeamFixtures):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.driver = create_driver(
            user=get_user_model().objects.create_user(username='alpha.driver'),
            name='Alpha Driver',
            sponsor=cls.alpha,
            status='approved',
        )
        CatalogProduct.objects.create(sponsor=cls.alpha, name='Alpha Mug', price_usd='5.00')
        PointTransaction.objects.create(
            driver=cls.driver,
            sponsor=cls.alpha,
            changed_by_user=cls.sponsor,
            point_change=100,
            reason='Start',
        )

    def deactivate(self):
        self.client.force_authenticate(self.admin)
        response = self.client.patch(
            reverse('accounts:admin-sponsor-company-detail', args=[self.alpha.pk]),
            {'is_active': False},
            format='json',
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.client.force_authenticate(None)

    def test_hidden_from_driver_sign_up(self):
        self.deactivate()

        names = {row['name'] for row in self.client.get(reverse('accounts:public-sponsors')).data}

        self.assertNotIn('Alpha Logistics', names)

    def test_its_sponsors_cannot_sign_in_or_keep_using_the_site(self):
        self.client.force_authenticate(self.sponsor)
        self.assertEqual(
            self.client.get(reverse('accounts:sponsor-team')).status_code, status.HTTP_200_OK
        )
        self.deactivate()

        login = self.client.post(
            reverse('accounts:login'),
            {'username': 'alpha.sponsor', 'password': PASSWORD},
            format='json',
        )
        self.assertEqual(login.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(login.data['code'], 'organization_inactive')

        # A fresh load, as a real request makes, so the cached company is not reused.
        self.client.force_authenticate(get_user_model().objects.get(pk=self.sponsor.pk))
        existing = self.client.get(reverse('accounts:sponsor-team'))
        self.assertEqual(existing.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn('not active', existing.data['detail'])

    def test_a_wrong_password_still_looks_like_a_wrong_password(self):
        self.deactivate()

        login = self.client.post(
            reverse('accounts:login'),
            {'username': 'alpha.sponsor', 'password': 'wrong'},
            format='json',
        )

        self.assertEqual(login.status_code, status.HTTP_400_BAD_REQUEST)

    def test_its_drivers_lose_the_catalog(self):
        self.client.force_authenticate(self.driver.user)
        self.assertEqual(self.client.get(reverse('catalog:browse')).status_code, 200)
        self.deactivate()

        self.client.force_authenticate(self.driver.user)
        response = self.client.get(reverse('catalog:browse'))

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_reactivating_restores_everything(self):
        self.deactivate()
        self.client.force_authenticate(self.admin)
        self.client.patch(
            reverse('accounts:admin-sponsor-company-detail', args=[self.alpha.pk]),
            {'is_active': True},
            format='json',
        )

        self.client.force_authenticate(self.driver.user)
        self.assertEqual(self.client.get(reverse('catalog:browse')).status_code, 200)
        self.assertEqual(self.driver.point_balance_for(self.alpha.pk), 100)


class AdminApprovalTests(TeamFixtures):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.applicant = create_driver(
            user=get_user_model().objects.create_user(username='new.driver'),
            name='New Driver',
            sponsor=cls.alpha,
            status='pending',
        )

    def setUp(self):
        self.client.force_authenticate(self.admin)

    def test_approving_a_pending_application_is_audited_as_an_approval(self):
        response = self.client.post(
            reverse('accounts:admin-driver-sponsor-assign', args=[self.applicant.user.pk]),
            {'sponsor_ids': [self.alpha.pk]},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        membership = self.applicant.memberships.get(sponsor=self.alpha)
        self.assertEqual(membership.status, DriverSponsorMembership.APPROVED)
        change = DriverStatusChange.objects.filter(driver=self.applicant).latest('pk')
        self.assertEqual(change.action, DriverStatusChange.APPROVED)
        self.assertEqual(change.changed_by_user, self.admin)

    def test_assigning_a_new_sponsor_is_still_an_assignment(self):
        self.client.post(
            reverse('accounts:admin-driver-sponsor-assign', args=[self.applicant.user.pk]),
            {'sponsor_ids': [self.beta.pk]},
            format='json',
        )

        change = DriverStatusChange.objects.filter(driver=self.applicant).latest('pk')
        self.assertEqual(change.action, DriverStatusChange.ASSIGNED)

    def test_rejecting_a_pending_application_is_audited_as_a_rejection(self):
        response = self.client.post(
            reverse(
                'accounts:admin-driver-sponsor-remove',
                args=[self.applicant.user.pk, self.alpha.pk],
            ),
            {'reason': 'Incomplete application'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        membership = self.applicant.memberships.get(sponsor=self.alpha)
        self.assertEqual(membership.status, DriverSponsorMembership.REJECTED)
        change = DriverStatusChange.objects.filter(driver=self.applicant).latest('pk')
        self.assertEqual(
            (change.action, change.reason), (DriverStatusChange.REJECTED, 'Incomplete application')
        )
