from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from reports.models import CompletedSale
from rest_framework import status
from rest_framework.test import APITestCase

from catalog.models import Redemption, RedemptionItem
from drivers.models import DriverStatusChange, PointTransaction
from drivers.testing import add_membership, create_driver, membership_status

from ..middleware import IMPERSONATION_STARTED_KEY
from ..models import (
    AdminImpersonationEvent,
    Notification,
    RegistrationSettings,
    SponsorAccount,
    SponsorCompany,
)
from .common import enroll_totp


class AdminUserListTests(APITestCase):
    url = reverse('accounts:admin-user-list')

    @classmethod
    def setUpTestData(cls):
        cls.company = SponsorCompany.objects.create(name='Palmetto Freight')
        cls.admin = get_user_model().objects.create_superuser(
            username='directory.admin',
            password='ExamplePassword123!',
            first_name='Directory',
            last_name='Admin',
        )
        enroll_totp(cls.admin)
        cls.driver_user = get_user_model().objects.create_user(
            username='marcus.driver',
            password='ExamplePassword123!',
        )
        create_driver(
            user=cls.driver_user,
            name='Marcus Alvarez',
            sponsor=cls.company,
            status='approved',
        )
        cls.sponsor_user = get_user_model().objects.create_user(
            username='dana.sponsor',
            password='ExamplePassword123!',
            first_name='Dana',
            last_name='Whitfield',
        )
        SponsorAccount.objects.create(user=cls.sponsor_user, company=cls.company)
        cls.orphan = get_user_model().objects.create_user(username='orphan.user')

    def test_only_admins_can_list_users(self):
        anonymous_response = self.client.get(self.url)
        self.client.force_authenticate(self.driver_user)
        driver_response = self.client.get(self.url)

        self.assertEqual(anonymous_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(driver_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_returns_each_application_role_and_excludes_orphans(self):
        self.client.force_authenticate(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [user['display_name'] for user in response.data],
            ['Dana Whitfield', 'Directory Admin', 'Marcus Alvarez'],
        )
        driver = next(user for user in response.data if user['role'] == 'driver')
        self.assertEqual(driver['display_name'], 'Marcus Alvarez')
        self.assertEqual([org['name'] for org in driver['sponsor_orgs']], ['Palmetto Freight'])
        self.assertNotIn('orphan.user', [user['username'] for user in response.data])

    def test_filters_by_role_and_searches_name_or_username(self):
        self.client.force_authenticate(self.admin)

        role_response = self.client.get(self.url, {'role': 'sponsor'})
        search_response = self.client.get(self.url, {'search': 'marcus'})

        self.assertEqual([user['username'] for user in role_response.data], ['dana.sponsor'])
        self.assertEqual([user['username'] for user in search_response.data], ['marcus.driver'])

    def test_rejects_an_unknown_role_filter(self):
        self.client.force_authenticate(self.admin)

        response = self.client.get(self.url, {'role': 'owner'})

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('role', response.data)


class AdminUserCreationTests(APITestCase):
    user_url = reverse('accounts:admin-user-list')
    company_url = reverse('accounts:admin-sponsor-company-list')

    @classmethod
    def setUpTestData(cls):
        cls.company = SponsorCompany.objects.create(name='Palmetto Freight')
        cls.admin = get_user_model().objects.create_superuser(
            username='creator.admin',
            password='ExamplePassword123!',
        )
        enroll_totp(cls.admin)
        cls.driver_user = get_user_model().objects.create_user(
            username='ordinary.driver',
            password='ExamplePassword123!',
        )
        create_driver(user=cls.driver_user, name='Ordinary Driver')

    def payload(self, **overrides):
        data = {
            'first_name': 'Jamie',
            'last_name': 'Rivera',
            'username': 'jamie.rivera',
            'email': 'jamie@example.com',
            'role': 'driver',
            'sponsor_org_id': self.company.id,
            'password': 'ExamplePassword123!',
            'password_confirm': 'ExamplePassword123!',
        }
        data.update(overrides)
        return data

    def test_only_admins_can_load_companies_or_create_users(self):
        self.client.force_authenticate(self.driver_user)

        company_response = self.client.get(self.company_url)
        create_response = self.client.post(
            self.user_url,
            self.payload(),
            format='json',
        )

        self.assertEqual(company_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(create_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_lists_sponsor_companies_alphabetically(self):
        SponsorCompany.objects.create(name='Blue Ridge Logistics')
        self.client.force_authenticate(self.admin)

        response = self.client.get(self.company_url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [company['name'] for company in response.data],
            ['Blue Ridge Logistics', 'Palmetto Freight'],
        )

    def test_creates_driver_with_optional_sponsor(self):
        self.client.force_authenticate(self.admin)

        response = self.client.post(self.user_url, self.payload(), format='json')

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = get_user_model().objects.get(username='jamie.rivera')
        self.assertEqual(user.driver_profile.name, 'Jamie Rivera')
        # Admin assignments are approved immediately and audited.
        self.assertEqual(membership_status(user.driver_profile, self.company), 'approved')
        self.assertTrue(
            DriverStatusChange.objects.filter(
                driver=user.driver_profile,
                sponsor=self.company,
                action=DriverStatusChange.ASSIGNED,
                changed_by_user=self.admin,
            ).exists()
        )
        self.assertEqual(response.data['role'], 'driver')
        # A brand-new account gets its welcome email, not a separate "added" notice.
        self.assertFalse(Notification.objects.filter(user=user).exists())

    def test_creates_driver_in_several_sponsors(self):
        other = SponsorCompany.objects.create(name='Blue Ridge Logistics')
        self.client.force_authenticate(self.admin)

        response = self.client.post(
            self.user_url,
            self.payload(sponsor_org_id=None, sponsor_org_ids=[self.company.id, other.id]),
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        driver = get_user_model().objects.get(username='jamie.rivera').driver_profile
        self.assertEqual(membership_status(driver, self.company), 'approved')
        self.assertEqual(membership_status(driver, other), 'approved')
        self.assertEqual(
            [org['name'] for org in response.data['sponsor_orgs']],
            ['Blue Ridge Logistics', 'Palmetto Freight'],
        )

    def test_rejects_weak_passwords_with_every_problem_under_the_password_field(self):
        self.client.force_authenticate(self.admin)

        for password, expected in (
            (
                'jamie.rivera',
                [
                    'Password must contain at least two uppercase letters.',
                    'Password must contain at least two numbers.',
                    'Password must not contain your username or email address.',
                    'The password is too similar to the username.',
                ],
            ),
            ('Maximilian12!R', ['The password is too similar to the first name.']),
        ):
            with self.subTest(password=password):
                response = self.client.post(
                    self.user_url,
                    self.payload(
                        first_name='Maximilian',
                        password=password,
                        password_confirm=password,
                    ),
                    format='json',
                )
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(response.data['password'], expected)

        self.assertFalse(get_user_model().objects.filter(username='jamie.rivera').exists())

    def test_creates_sponsor_with_required_organization(self):
        self.client.force_authenticate(self.admin)
        data = self.payload(
            username='sponsor.user',
            email='sponsor@example.com',
            role='sponsor',
        )

        response = self.client.post(self.user_url, data, format='json')

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = get_user_model().objects.get(username='sponsor.user')
        self.assertEqual(user.sponsor_account.company, self.company)
        self.assertEqual(
            [org['name'] for org in response.data['sponsor_orgs']], ['Palmetto Freight']
        )

    def test_creates_staff_superuser_for_admin_role(self):
        self.client.force_authenticate(self.admin)
        data = self.payload(
            username='new.admin',
            email='new.admin@example.com',
            role='admin',
            sponsor_org_id=None,
            current_password='ExamplePassword123!',
        )

        response = self.client.post(self.user_url, data, format='json')

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        user = get_user_model().objects.get(username='new.admin')
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertEqual(response.data['role'], 'admin')

    def test_rejects_duplicate_username_and_email_case_insensitively(self):
        get_user_model().objects.create_user(
            username='existing.user',
            email='existing@example.com',
        )
        self.client.force_authenticate(self.admin)

        response = self.client.post(
            self.user_url,
            self.payload(
                username='EXISTING.USER',
                email='EXISTING@EXAMPLE.COM',
            ),
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('username', response.data)
        self.assertIn('email', response.data)

    def test_requires_an_organization_for_sponsor_accounts(self):
        self.client.force_authenticate(self.admin)

        response = self.client.post(
            self.user_url,
            self.payload(
                username='sponsor.without.org',
                email='sponsor.without.org@example.com',
                role='sponsor',
                sponsor_org_id=None,
            ),
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('sponsor_org_id', response.data)


class AdminAccountDetailTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser(
            username='admin.manager',
            password='ExamplePassword123!',
            email='manager@example.com',
        )
        enroll_totp(cls.admin)
        cls.other_admin = get_user_model().objects.create_superuser(
            username='other.admin',
            password='ExamplePassword123!',
            first_name='Other',
            last_name='Administrator',
            email='other@example.com',
        )
        cls.driver_user = get_user_model().objects.create_user(
            username='ordinary.driver',
            password='ExamplePassword123!',
        )
        create_driver(user=cls.driver_user, name='Ordinary Driver')

    def detail_url(self, user=None):
        return reverse(
            'accounts:admin-account-detail',
            kwargs={'user_id': (user or self.other_admin).id},
        )

    def test_admin_can_review_another_admin(self):
        self.client.force_authenticate(self.admin)

        response = self.client.get(self.detail_url())

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['role'], 'admin')
        self.assertEqual(response.data['email'], 'other@example.com')

    def test_admin_can_update_another_admin_identity_and_status(self):
        self.client.force_authenticate(self.admin)

        response = self.client.patch(
            self.detail_url(),
            {
                'first_name': 'Updated',
                'last_name': 'Administrator',
                'username': 'updated.admin',
                'email': 'updated@example.com',
                'is_active': False,
                'current_password': 'ExamplePassword123!',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.other_admin.refresh_from_db()
        self.assertEqual(self.other_admin.first_name, 'Updated')
        self.assertEqual(self.other_admin.username, 'updated.admin')
        self.assertFalse(self.other_admin.is_active)
        self.assertTrue(self.other_admin.is_staff)
        self.assertTrue(self.other_admin.is_superuser)

    def test_admin_cannot_use_other_admin_route_on_self(self):
        self.client.force_authenticate(self.admin)

        response = self.client.patch(
            self.detail_url(self.admin),
            {'is_active': False},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_admin_must_enroll_mfa_before_reviewing_another_admin(self):
        unenrolled_admin = get_user_model().objects.create_superuser(
            username='unenrolled.admin',
            password='ExamplePassword123!',
            email='unenrolled@example.com',
        )
        self.client.force_authenticate(unenrolled_admin)

        response = self.client.get(self.detail_url())

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_non_admin_cannot_review_or_update_admin(self):
        self.client.force_authenticate(self.driver_user)

        get_response = self.client.get(self.detail_url())
        patch_response = self.client.patch(
            self.detail_url(),
            {'first_name': 'Changed'},
            format='json',
        )

        self.assertEqual(get_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(patch_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_rejects_duplicate_admin_identity_fields(self):
        get_user_model().objects.create_user(
            username='existing.user',
            email='existing@example.com',
        )
        self.client.force_authenticate(self.admin)

        response = self.client.patch(
            self.detail_url(),
            {
                'username': 'EXISTING.USER',
                'email': 'EXISTING@EXAMPLE.COM',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('username', response.data)
        self.assertIn('email', response.data)

    def test_rejects_invalid_admin_identity_fields(self):
        self.client.force_authenticate(self.admin)

        response = self.client.patch(
            self.detail_url(),
            {
                'first_name': '1234',
                'username': 'root',
                'email': 'not-an-email',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('first_name', response.data)
        self.assertIn('username', response.data)
        self.assertIn('email', response.data)

    def test_admin_can_delete_another_admin_with_password(self):
        self.client.force_authenticate(self.admin)

        response = self.client.delete(
            self.detail_url(), {'current_password': 'ExamplePassword123!'}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(get_user_model().objects.filter(pk=self.other_admin.pk).exists())

    def test_deleting_an_admin_requires_the_correct_password(self):
        self.client.force_authenticate(self.admin)

        missing = self.client.delete(self.detail_url(), {}, format='json')
        wrong = self.client.delete(
            self.detail_url(), {'current_password': 'WrongPassword123!'}, format='json'
        )

        self.assertEqual(missing.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(wrong.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('current_password', wrong.data)
        self.assertTrue(get_user_model().objects.filter(pk=self.other_admin.pk).exists())

    def test_admin_cannot_delete_their_own_account(self):
        self.client.force_authenticate(self.admin)

        response = self.client.delete(
            self.detail_url(self.admin), {'current_password': 'ExamplePassword123!'}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(get_user_model().objects.filter(pk=self.admin.pk).exists())

    def test_non_admin_cannot_delete_accounts(self):
        self.client.force_authenticate(self.driver_user)

        response = self.client.delete(
            self.detail_url(), {'current_password': 'ExamplePassword123!'}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertTrue(get_user_model().objects.filter(pk=self.other_admin.pk).exists())

class AdminSponsorDetailTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = SponsorCompany.objects.create(name='Palmetto Freight')
        cls.other_company = SponsorCompany.objects.create(name='Blue Ridge Logistics')
        cls.admin = get_user_model().objects.create_superuser(
            username='sponsor.manager', password='ExamplePassword123!'
        )
        enroll_totp(cls.admin)
        cls.sponsor_user = get_user_model().objects.create_user(
            username='dana.sponsor',
            password='ExamplePassword123!',
            first_name='Dana',
            last_name='Whitfield',
            email='dana@example.com',
        )
        SponsorAccount.objects.create(user=cls.sponsor_user, company=cls.company)
        cls.driver_user = get_user_model().objects.create_user(
            username='ordinary.driver', password='ExamplePassword123!'
        )
        create_driver(user=cls.driver_user, name='Ordinary Driver')

    def detail_url(self, user=None):
        return reverse(
            'accounts:admin-sponsor-detail',
            kwargs={'user_id': (user or self.sponsor_user).id},
        )

    def test_admin_can_load_sponsor_details(self):
        self.client.force_authenticate(self.admin)

        response = self.client.get(self.detail_url())

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['role'], 'sponsor')
        self.assertEqual(response.data['sponsor_org']['name'], 'Palmetto Freight')
        self.assertEqual(response.data['email'], 'dana@example.com')

    def test_non_admin_cannot_view_or_edit_sponsor(self):
        self.client.force_authenticate(self.driver_user)

        get_response = self.client.get(self.detail_url())
        patch_response = self.client.patch(
            self.detail_url(), {'first_name': 'Changed'}, format='json'
        )

        self.assertEqual(get_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(patch_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_driver_id_is_not_exposed_as_a_sponsor_detail(self):
        self.client.force_authenticate(self.admin)

        response = self.client.get(self.detail_url(self.driver_user))

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_admin_can_update_sponsor_identity_company_and_status(self):
        self.client.force_authenticate(self.admin)

        response = self.client.patch(
            self.detail_url(),
            {
                'first_name': 'Danielle',
                'last_name': 'Whitfield',
                'username': 'danielle.sponsor',
                'email': 'danielle@example.com',
                'sponsor_org_id': self.other_company.id,
                'is_active': False,
                'current_password': 'ExamplePassword123!',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.sponsor_user.refresh_from_db()
        self.sponsor_user.sponsor_account.refresh_from_db()
        self.assertEqual(self.sponsor_user.first_name, 'Danielle')
        self.assertEqual(self.sponsor_user.sponsor_account.company, self.other_company)
        self.assertFalse(self.sponsor_user.is_active)

    def test_rejects_duplicate_username_and_email(self):
        get_user_model().objects.create_user(username='existing.user', email='existing@example.com')
        self.client.force_authenticate(self.admin)

        response = self.client.patch(
            self.detail_url(),
            {
                'username': 'EXISTING.USER',
                'email': 'EXISTING@EXAMPLE.COM',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('username', response.data)
        self.assertIn('email', response.data)

    def test_admin_can_delete_sponsor_and_keep_the_organization(self):
        self.client.force_authenticate(self.admin)

        response = self.client.delete(
            self.detail_url(), {'current_password': 'ExamplePassword123!'}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(get_user_model().objects.filter(pk=self.sponsor_user.pk).exists())
        self.assertFalse(SponsorAccount.objects.filter(user_id=self.sponsor_user.pk).exists())
        self.assertTrue(SponsorCompany.objects.filter(pk=self.company.pk).exists())

class AdminDriverDetailTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.company = SponsorCompany.objects.create(name='Palmetto Freight')
        cls.other_company = SponsorCompany.objects.create(name='Blue Ridge Logistics')
        cls.admin = get_user_model().objects.create_superuser(
            username='driver.manager', password='ExamplePassword123!'
        )
        enroll_totp(cls.admin)
        cls.driver_user = get_user_model().objects.create_user(
            username='tasha.driver',
            password='ExamplePassword123!',
            email='tasha@example.com',
        )
        create_driver(
            user=cls.driver_user,
            name='Tasha Greene',
            sponsor=cls.company,
            status='approved',
        )
        cls.sponsor_user = get_user_model().objects.create_user(
            username='ordinary.sponsor', password='ExamplePassword123!'
        )
        SponsorAccount.objects.create(user=cls.sponsor_user, company=cls.company)

    def detail_url(self, user=None):
        return reverse(
            'accounts:admin-driver-detail',
            kwargs={'user_id': (user or self.driver_user).id},
        )

    def test_admin_can_load_driver_details(self):
        self.client.force_authenticate(self.admin)

        response = self.client.get(self.detail_url())

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['display_name'], 'Tasha Greene')
        self.assertEqual(response.data['role'], 'driver')
        self.assertEqual(
            response.data['sponsor_memberships'],
            [
                {
                    'sponsor': {'id': self.company.id, 'name': 'Palmetto Freight'},
                    'status': 'approved',
                    'point_balance': 0,
                    'updated_at': response.data['sponsor_memberships'][0]['updated_at'],
                }
            ],
        )
        self.assertIsNone(response.data['profile_picture_url'])

    def test_lists_every_sponsor_with_its_own_status_and_balance(self):
        driver = self.driver_user.driver_profile
        add_membership(driver, self.other_company, 'rejected')
        PointTransaction.objects.create(
            driver=driver, sponsor=self.company, point_change=40, reason='Bonus'
        )
        self.client.force_authenticate(self.admin)

        response = self.client.get(self.detail_url())

        self.assertEqual(
            [
                (row['sponsor']['name'], row['status'], row['point_balance'])
                for row in response.data['sponsor_memberships']
            ],
            [('Blue Ridge Logistics', 'rejected', 0), ('Palmetto Freight', 'approved', 40)],
        )

    def test_non_admin_cannot_view_or_edit_driver(self):
        self.client.force_authenticate(self.sponsor_user)

        get_response = self.client.get(self.detail_url())
        patch_response = self.client.patch(
            self.detail_url(), {'display_name': 'Changed'}, format='json'
        )

        self.assertEqual(get_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(patch_response.status_code, status.HTTP_403_FORBIDDEN)

    def test_sponsor_id_is_not_exposed_as_driver_detail(self):
        self.client.force_authenticate(self.admin)

        response = self.client.get(self.detail_url(self.sponsor_user))

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_admin_can_update_driver(self):
        self.client.force_authenticate(self.admin)

        response = self.client.patch(
            self.detail_url(),
            {
                'display_name': 'Tasha Green',
                'username': 'tasha.green',
                'email': 'tasha.green@example.com',
                'is_active': False,
                'current_password': 'ExamplePassword123!',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.driver_user.refresh_from_db()
        self.driver_user.driver_profile.refresh_from_db()
        self.assertEqual(self.driver_user.driver_profile.name, 'Tasha Green')
        self.assertEqual(
            membership_status(self.driver_user.driver_profile, self.company), 'approved'
        )
        self.assertFalse(self.driver_user.is_active)

    def assign_url(self):
        return reverse(
            'accounts:admin-driver-sponsor-assign', kwargs={'user_id': self.driver_user.id}
        )

    def remove_url(self, company):
        return reverse(
            'accounts:admin-driver-sponsor-remove',
            kwargs={'user_id': self.driver_user.id, 'sponsor_id': company.id},
        )

    def test_admin_adds_a_driver_to_another_sponsor_approved_immediately(self):
        third = SponsorCompany.objects.create(name='Coastal Carriers')
        driver = self.driver_user.driver_profile
        add_membership(driver, third, 'pending')
        self.client.force_authenticate(self.admin)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.assign_url(),
                {'sponsor_ids': [self.other_company.id, third.id, self.company.id]},
                format='json',
            )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(
            [(row['sponsor']['name'], row['status']) for row in response.data['sponsor_memberships']],
            [
                ('Blue Ridge Logistics', 'approved'),
                ('Coastal Carriers', 'approved'),
                ('Palmetto Freight', 'approved'),
            ],
        )
        # Only the two changes are audited; the existing membership is untouched.
        # The new sponsor is an assignment; the pending application an approval.
        audited = DriverStatusChange.objects.filter(driver=driver, changed_by_user=self.admin)
        self.assertCountEqual(
            audited.values_list('sponsor__name', 'action'),
            [
                ('Blue Ridge Logistics', DriverStatusChange.ASSIGNED),
                ('Coastal Carriers', DriverStatusChange.APPROVED),
            ],
        )
        self.assertEqual(response.data['status_history'][0]['action'], 'approved')

    def test_admin_removes_one_sponsor_without_touching_the_others(self):
        driver = self.driver_user.driver_profile
        add_membership(driver, self.other_company)
        self.client.force_authenticate(self.admin)

        missing_reason = self.client.post(self.remove_url(self.other_company), {}, format='json')
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.remove_url(self.other_company),
                {'reason': 'Contract ended'},
                format='json',
            )

        self.assertEqual(missing_reason.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(membership_status(driver, self.other_company), 'dropped')
        self.assertEqual(membership_status(driver, self.company), 'approved')
        record = DriverStatusChange.objects.get(driver=driver, action=DriverStatusChange.REMOVED)
        self.assertEqual(
            (record.sponsor, record.reason, record.changed_by_user),
            (self.other_company, 'Contract ended', self.admin),
        )
        self.assertEqual(response.data['status_history'][0]['reason'], 'Contract ended')
        # Removing a sponsor the driver is not active with is a 404.
        again = self.client.post(
            self.remove_url(self.other_company), {'reason': 'Again'}, format='json'
        )
        self.assertEqual(again.status_code, status.HTTP_404_NOT_FOUND)

    def test_admin_removing_a_pending_application_rejects_it(self):
        driver = self.driver_user.driver_profile
        add_membership(driver, self.other_company, 'pending')
        self.client.force_authenticate(self.admin)

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                self.remove_url(self.other_company), {'reason': 'Incomplete'}, format='json'
            )

        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(membership_status(driver, self.other_company), 'rejected')
        # Audited as a rejection, the same as when the sponsor declines it.
        self.assertEqual(
            DriverStatusChange.objects.get(driver=driver).action, DriverStatusChange.REJECTED
        )
        notice = Notification.objects.get(user=self.driver_user)
        self.assertIn('declined your application', notice.message)

    def test_only_admins_assign_or_remove_sponsors(self):
        self.client.force_authenticate(self.sponsor_user)

        assign = self.client.post(
            self.assign_url(), {'sponsor_ids': [self.other_company.id]}, format='json'
        )
        remove = self.client.post(
            self.remove_url(self.company), {'reason': 'No'}, format='json'
        )

        self.assertEqual(assign.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(remove.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(membership_status(self.driver_user.driver_profile, self.company), 'approved')

    def test_rejects_invalid_or_duplicate_identity_fields(self):
        get_user_model().objects.create_user(username='existing.user', email='existing@example.com')
        self.client.force_authenticate(self.admin)

        response = self.client.patch(
            self.detail_url(),
            {
                'display_name': '   ',
                'username': 'EXISTING.USER',
                'email': 'EXISTING@EXAMPLE.COM',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('display_name', response.data)
        self.assertIn('username', response.data)
        self.assertIn('email', response.data)

    def test_admin_can_delete_driver_with_points_and_purchase_history(self):
        driver = self.driver_user.driver_profile
        PointTransaction.objects.create(
            driver=driver, sponsor=self.company, changed_by_user=self.sponsor_user,
            point_change=500, reason='Safe driving',
        )
        PointTransaction.all_objects.create(
            driver=driver, sponsor=self.company, changed_by_user=self.sponsor_user,
            point_change=-20, reason='Undone adjustment', undone_at=timezone.now(),
        )
        now = timezone.now()
        sale = CompletedSale.objects.create(
            driver=driver, sponsor=self.company, reference='delete-me',
            gross_amount_usd=Decimal('1.00'), completed_at=now,
        )
        redemption = Redemption.objects.create(
            driver=driver, sponsor=self.company, sale=sale, total_points=100, completed_at=now,
        )
        RedemptionItem.objects.create(
            redemption=redemption, product_name='Mug', unit_price_usd=Decimal('1.00'),
            unit_points=100,
        )
        self.client.force_authenticate(self.admin)

        response = self.client.delete(
            self.detail_url(), {'current_password': 'ExamplePassword123!'}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(get_user_model().objects.filter(pk=self.driver_user.pk).exists())
        self.assertFalse(PointTransaction.all_objects.filter(driver_id=driver.pk).exists())
        self.assertFalse(CompletedSale.objects.filter(pk=sale.pk).exists())
        self.assertFalse(Redemption.objects.filter(pk=redemption.pk).exists())
        self.assertTrue(SponsorCompany.objects.filter(pk=self.company.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=self.sponsor_user.pk).exists())

    def test_deleting_a_driver_requires_the_correct_password(self):
        self.client.force_authenticate(self.admin)

        response = self.client.delete(
            self.detail_url(), {'current_password': 'WrongPassword123!'}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(get_user_model().objects.filter(pk=self.driver_user.pk).exists())

class AdminImpersonationTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(
            username='admin.viewer',
            password='ExamplePassword123!',
            first_name='Avery',
            last_name='Admin',
            is_staff=True,
        )
        self.driver_user = User.objects.create_user(
            username='driver.target',
            password='ExamplePassword123!',
            email='driver@example.com',
        )
        create_driver(user=self.driver_user, name='Drew Driver')
        self.company = SponsorCompany.objects.create(name='Palmetto Freight')
        self.sponsor_user = User.objects.create_user(
            username='sponsor.target',
            password='ExamplePassword123!',
            first_name='Sam',
            last_name='Sponsor',
        )
        SponsorAccount.objects.create(user=self.sponsor_user, company=self.company)
        enroll_totp(self.admin)
        enroll_totp(self.sponsor_user)
        self.client.login(username='admin.viewer', password='ExamplePassword123!')

    def start(self, user):
        return self.client.post(
            reverse('accounts:admin-impersonation-start', args=[user.id]),
            {},
            format='json',
        )

    def test_admin_can_view_as_driver_then_return_to_admin(self):
        started = self.start(self.driver_user)

        self.assertEqual(started.status_code, status.HTTP_200_OK)
        self.assertEqual(started.data['account_type'], 'driver')
        self.assertTrue(started.data['impersonation']['active'])
        self.assertEqual(
            self.client.get(reverse('accounts:me')).data['user']['id'], self.driver_user.id
        )

        stopped = self.client.post(reverse('accounts:admin-impersonation-stop'))
        self.assertEqual(stopped.status_code, status.HTTP_200_OK)
        self.assertEqual(stopped.data['id'], self.admin.id)
        self.assertEqual(stopped.data['account_type'], 'admin')
        self.assertEqual(
            list(
                AdminImpersonationEvent.objects.values_list('action', flat=True).order_by(
                    'created_at'
                )
            ),
            ['start', 'stop'],
        )

    def test_admin_can_view_as_sponsor(self):
        response = self.start(self.sponsor_user)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['account_type'], 'sponsor')
        self.assertEqual(response.data['company'], self.company.name)

    def test_admin_without_mfa_cannot_start_view_as(self):
        self.admin.mfa_settings.delete()

        response = self.start(self.driver_user)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(AdminImpersonationEvent.objects.exists())

    def test_required_target_mfa_must_be_enrolled(self):
        self.sponsor_user.mfa_settings.delete()
        self.company.driver_mfa_required = True
        self.company.save(update_fields=['driver_mfa_required'])
        add_membership(self.driver_user.driver_profile, self.company)

        for target in (self.sponsor_user, self.driver_user):
            with self.subTest(role=target.username):
                response = self.start(target)
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                self.assertEqual(response.data['code'], 'view_as_target_mfa_required')
                self.assertNotIn('admin_impersonation_target_id', self.client.session)
        self.assertFalse(AdminImpersonationEvent.objects.exists())

    def test_non_admin_and_invalid_targets_are_rejected(self):
        other_admin = get_user_model().objects.create_user(
            username='other.admin',
            password='ExamplePassword123!',
            is_staff=True,
        )
        self.assertEqual(self.start(other_admin).status_code, status.HTTP_400_BAD_REQUEST)
        self.driver_user.is_active = False
        self.driver_user.save(update_fields=['is_active'])
        self.assertEqual(self.start(self.driver_user).status_code, status.HTTP_400_BAD_REQUEST)

        self.client.logout()
        self.client.login(username='sponsor.target', password='ExamplePassword123!')
        self.assertEqual(self.start(self.driver_user).status_code, status.HTTP_403_FORBIDDEN)

    def test_sensitive_account_mutations_are_blocked_while_viewing_as(self):
        self.start(self.driver_user)

        response = self.client.post(
            reverse('accounts:change-password'),
            {'password': 'AnotherPassword123!', 'password_confirm': 'AnotherPassword123!'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.driver_user.refresh_from_db()
        self.assertTrue(self.driver_user.check_password('ExamplePassword123!'))

    def test_expired_session_returns_to_admin_and_is_audited(self):
        self.start(self.driver_user)
        session = self.client.session
        session[IMPERSONATION_STARTED_KEY] = (timezone.now() - timedelta(hours=1)).isoformat()
        session.save()

        response = self.client.get(reverse('accounts:me'))

        self.assertEqual(response.data['user']['id'], self.admin.id)
        self.assertEqual(response.data['user']['impersonation']['code'], 'view_as_expired')
        self.assertTrue(
            AdminImpersonationEvent.objects.filter(
                action='expire', target=self.driver_user
            ).exists()
        )

    def test_invalidated_session_blocks_requests_until_return_is_acknowledged(self):
        self.start(self.driver_user)
        self.driver_user.is_active = False
        self.driver_user.save(update_fields=['is_active'])

        for _ in range(2):
            response = self.client.patch(
                reverse('accounts:admin-driver-detail', args=[self.driver_user.id]),
                {'is_active': True},
                format='json',
            )
            self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
            self.assertEqual(response.json()['code'], 'view_as_inactive_target')
        self.driver_user.refresh_from_db()
        self.assertFalse(self.driver_user.is_active)
        me = self.client.get(reverse('accounts:me'))
        self.assertEqual(me.data['user']['id'], self.admin.id)
        stopped = self.client.post(reverse('accounts:admin-impersonation-stop'))
        self.assertEqual(stopped.status_code, status.HTTP_200_OK)
        self.assertEqual(stopped.data['id'], self.admin.id)

    def test_target_losing_required_mfa_ends_active_session(self):
        self.start(self.sponsor_user)
        self.sponsor_user.mfa_settings.delete()

        response = self.client.get(reverse('accounts:me'))

        self.assertEqual(response.data['user']['id'], self.admin.id)
        self.assertEqual(
            response.data['user']['impersonation']['code'], 'view_as_target_mfa_required'
        )

    def test_malformed_start_timestamp_ends_session_without_server_error(self):
        self.start(self.driver_user)
        session = self.client.session
        session[IMPERSONATION_STARTED_KEY] = 'invalid timestamp'
        session.save()

        response = self.client.post(reverse('accounts:admin-impersonation-stop'))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['id'], self.admin.id)


class AdminRegistrationSettingsTests(APITestCase):
    url = reverse('accounts:admin-registration-settings')

    @classmethod
    def setUpTestData(cls):
        company = SponsorCompany.objects.create(name='Palmetto Freight')
        cls.admin = get_user_model().objects.create_superuser(
            username='settings.admin',
            password='ExamplePassword123!',
        )
        enroll_totp(cls.admin)
        cls.unenrolled_admin = get_user_model().objects.create_superuser(
            username='new.admin',
            password='ExamplePassword123!',
        )
        cls.sponsor_user = get_user_model().objects.create_user(
            username='dana.sponsor',
            password='ExamplePassword123!',
        )
        SponsorAccount.objects.create(user=cls.sponsor_user, company=company)
        enroll_totp(cls.sponsor_user)
        cls.driver_user = get_user_model().objects.create_user(
            username='marcus.driver',
            password='ExamplePassword123!',
        )
        create_driver(user=cls.driver_user, name='Marcus Alvarez', sponsor=company)

    def test_admin_reads_default_setting(self):
        self.client.force_authenticate(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['email_verification_required'], False)

    def test_admin_can_toggle_email_verification(self):
        self.client.force_authenticate(self.admin)

        response = self.client.patch(self.url, {'email_verification_required': True}, format='json')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['email_verification_required'], True)
        self.assertTrue(RegistrationSettings.load().email_verification_required)

        response = self.client.patch(
            self.url, {'email_verification_required': False}, format='json'
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(RegistrationSettings.load().email_verification_required)

    def test_admin_sets_support_contact(self):
        self.client.force_authenticate(self.admin)

        response = self.client.patch(
            self.url,
            {'support_email': 'Support@GoodDriver.example.com', 'support_phone': '(800) 555-0123'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        settings_row = RegistrationSettings.load()
        self.assertEqual(settings_row.support_email, 'support@gooddriver.example.com')
        self.assertEqual(settings_row.support_phone, '+18005550123')

        for payload in ({'support_email': 'nope'}, {'support_phone': '12'}):
            with self.subTest(payload=payload):
                response = self.client.patch(self.url, payload, format='json')
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_invalid_value_is_rejected(self):
        self.client.force_authenticate(self.admin)

        response = self.client.patch(
            self.url, {'email_verification_required': 'sometimes'}, format='json'
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(RegistrationSettings.load().email_verification_required)

    def test_non_admins_cannot_read_or_change_setting(self):
        anonymous = self.client.patch(
            self.url, {'email_verification_required': True}, format='json'
        )
        self.assertIn(
            anonymous.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN)
        )

        for user in (self.sponsor_user, self.driver_user):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(self.url).status_code, status.HTTP_403_FORBIDDEN)
            response = self.client.patch(
                self.url, {'email_verification_required': True}, format='json'
            )
            self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        self.assertFalse(RegistrationSettings.load().email_verification_required)

    def test_admin_without_mfa_cannot_change_setting(self):
        self.client.force_authenticate(self.unenrolled_admin)

        response = self.client.patch(self.url, {'email_verification_required': True}, format='json')

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(RegistrationSettings.load().email_verification_required)
