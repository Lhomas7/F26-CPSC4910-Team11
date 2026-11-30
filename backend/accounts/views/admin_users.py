from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import status
from rest_framework.exceptions import ValidationError as DRFValidationError
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

from drivers.services import DriverMembershipError, admin_assign_sponsors, admin_remove_sponsor

from ..middleware import (
    IMPERSONATION_ENDED_KEY,
    IMPERSONATION_TARGET_KEY,
    begin_impersonation,
    clear_impersonation,
    client_ip,
    impersonation_details,
    impersonator_role,
)
from ..models import AdminImpersonationEvent, RegistrationSettings, SponsorCompany
from ..permissions import MFAEnrolled
from ..sensitive import hide_sensitive_data
from ..serializers import (
    AdminAccountDetailSerializer,
    AdminDriverDetailSerializer,
    AdminDriverSponsorAssignSerializer,
    AdminDriverSponsorRemoveSerializer,
    AdminSponsorDetailSerializer,
    AdminSponsorOrganizationSerializer,
    AdminUserCreateSerializer,
    AdminUserListSerializer,
    RegistrationSettingsSerializer,
    SponsorCompanySerializer,
)
from ..services import get_account_type, get_public_user
from ..services.account_deletion import delete_user_account
from ..services.impersonation import view_as_eligibility
from ..services.reauth import current_password_error


def delete_account_response(request, account):
    """Permanently delete an account once the admin confirms their password."""
    error = current_password_error(request.user, request.data.get('current_password'))
    if error:
        return error
    if request.session.get(IMPERSONATION_TARGET_KEY) == account.pk:
        return Response(
            {'detail': 'Stop viewing as this account before deleting it.'},
            status=status.HTTP_409_CONFLICT,
        )
    delete_user_account(account)
    return Response(status=status.HTTP_204_NO_CONTENT)


def deactivation_password_error(request, account):
    """Deactivating an active account locks its owner out, so confirm the admin."""
    if account.is_active and request.data.get('is_active') is False:
        return current_password_error(request.user, request.data.get('current_password'))
    return None


class AdminImpersonationStartView(APIView):
    permission_classes = [IsAdminUser, MFAEnrolled]

    def post(self, request, user_id):
        if request.session.get(IMPERSONATION_TARGET_KEY):
            return Response(
                {
                    'code': 'view_as_already_active',
                    'detail': 'Stop the current view-as session before starting another.',
                },
                status=status.HTTP_409_CONFLICT,
            )

        target = get_object_or_404(get_user_model(), pk=user_id)
        target_role = get_account_type(target)
        ineligible = view_as_eligibility(target)
        if ineligible:
            return Response(ineligible, status=status.HTTP_400_BAD_REQUEST)

        begin_impersonation(request, target, target_role)

        public_user = get_public_user(target)
        public_user['impersonation'] = impersonation_details(
            request,
            target,
            admin=request.user,
        )
        return Response(public_user)


class AdminImpersonationStopView(APIView):
    """End a View-As session and return to the signed-in account.

    Serves both /api/admin/impersonation/stop/ and /api/view-as/stop/, so a
    sponsor user viewing as a driver stops the same way an administrator does.
    """

    permission_classes = ()

    def post(self, request):
        admin = getattr(request, 'real_user', request.user)
        target_id = request.session.get(IMPERSONATION_TARGET_KEY)
        can_view_as = admin.is_authenticated and (
            admin.is_staff or get_account_type(admin) == 'sponsor'
        )
        # Acknowledge a session already ended by middleware. This also makes
        # returning safe when expiration races the user's stop request.
        if can_view_as and request.session.get(IMPERSONATION_ENDED_KEY):
            request.session.pop(IMPERSONATION_ENDED_KEY, None)
            return Response(get_public_user(admin))
        if not can_view_as or not target_id:
            return Response(
                {'detail': 'No active view-as session was found.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        target = get_user_model().objects.filter(pk=target_id).first()
        target_role = get_account_type(target) if target else None
        role = impersonator_role(request.session)
        clear_impersonation(request.session)
        if target and target_role in ('driver', 'sponsor'):
            AdminImpersonationEvent.objects.create(
                admin=admin,
                target=target,
                target_role=target_role,
                impersonator_role=role,
                action='stop',
                reason='view_as_stopped',
                ip_address=client_ip(request),
            )
        return Response(get_public_user(admin))


@method_decorator(never_cache, name='dispatch')
@hide_sensitive_data
class AdminUserListView(APIView):
    permission_classes = [IsAdminUser, MFAEnrolled]

    def get(self, request):
        role = request.query_params.get('role', '').strip().lower()
        search = request.query_params.get('search', '').strip()
        if role and role not in {'driver', 'sponsor', 'admin'}:
            raise DRFValidationError({'role': 'Choose driver, sponsor, or admin.'})

        # Exclude orphan Django users that have no application role.
        users = (
            get_user_model()
            .objects.filter(
                Q(is_staff=True)
                | Q(driver_profile__isnull=False)
                | Q(sponsor_account__isnull=False)
            )
            .select_related('driver_profile', 'sponsor_account__company')
            .prefetch_related('driver_profile__memberships__sponsor')
            .distinct()
        )

        if role == 'admin':
            users = users.filter(is_staff=True)
        elif role == 'driver':
            users = users.filter(is_staff=False, driver_profile__isnull=False)
        elif role == 'sponsor':
            users = users.filter(is_staff=False, sponsor_account__isnull=False)

        if search:
            users = users.filter(
                Q(username__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(driver_profile__name__icontains=search)
            ).distinct()

        data = AdminUserListSerializer(users, many=True).data
        return Response(sorted(data, key=lambda user: user['display_name'].casefold()))

    def post(self, request):
        # A new administrator gets full control of the site, so confirm who is asking.
        if request.data.get('role') == 'admin':
            error = current_password_error(request.user, request.data.get('current_password'))
            if error:
                return error
        serializer = AdminUserCreateSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            AdminUserListSerializer(user).data,
            status=status.HTTP_201_CREATED,
        )


def _organizations_with_counts():
    return SponsorCompany.objects.annotate(
        sponsor_count=Count('sponsor_accounts', distinct=True),
        driver_count=Count(
            'driver_memberships',
            filter=Q(driver_memberships__status='approved'),
            distinct=True,
        ),
    )


@method_decorator(never_cache, name='dispatch')
class AdminSponsorCompanyListView(APIView):
    permission_classes = [IsAdminUser, MFAEnrolled]

    def get(self, request):
        companies = SponsorCompany.objects.order_by('name')
        # ?detail=1 gives the full records for the organizations panel; the
        # short form is what the pickers across the admin pages use.
        if request.query_params.get('detail'):
            companies = _organizations_with_counts().order_by('name')
            return Response(AdminSponsorOrganizationSerializer(companies, many=True).data)
        return Response(SponsorCompanySerializer(companies, many=True).data)

    def post(self, request):
        serializer = AdminSponsorOrganizationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        company = serializer.save()
        company = _organizations_with_counts().get(pk=company.pk)
        return Response(
            AdminSponsorOrganizationSerializer(company).data, status=status.HTTP_201_CREATED
        )


@method_decorator(never_cache, name='dispatch')
class AdminSponsorCompanyDetailView(APIView):
    permission_classes = [IsAdminUser, MFAEnrolled]
    http_method_names = ['get', 'patch', 'options']

    def get(self, request, company_id):
        company = get_object_or_404(_organizations_with_counts(), pk=company_id)
        return Response(AdminSponsorOrganizationSerializer(company).data)

    def patch(self, request, company_id):
        company = get_object_or_404(SponsorCompany, pk=company_id)
        serializer = AdminSponsorOrganizationSerializer(company, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        company = _organizations_with_counts().get(pk=company.pk)
        return Response(AdminSponsorOrganizationSerializer(company).data)


class AdminRegistrationSettingsView(APIView):
    """Site-wide account creation options, such as requiring email verification."""

    permission_classes = [IsAdminUser, MFAEnrolled]

    def get(self, request):
        return Response(RegistrationSettingsSerializer(RegistrationSettings.load()).data)

    def patch(self, request):
        serializer = RegistrationSettingsSerializer(
            RegistrationSettings.load(),
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


@method_decorator(never_cache, name='dispatch')
class AdminAccountDetailView(APIView):
    permission_classes = [IsAdminUser, MFAEnrolled]

    def get_object(self, request, user_id):
        # Self-service profile editing has its own endpoint. Keeping this route
        # other-admin-only prevents accidental self-deactivation or lockout.
        return get_object_or_404(
            get_user_model().objects.filter(is_staff=True).exclude(pk=request.user.pk),
            pk=user_id,
        )

    def get(self, request, user_id):
        return Response(AdminAccountDetailSerializer(self.get_object(request, user_id)).data)

    def patch(self, request, user_id):
        account = self.get_object(request, user_id)
        error = deactivation_password_error(request, account)
        if error:
            return error
        serializer = AdminAccountDetailSerializer(
            account,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


    def delete(self, request, user_id):
        return delete_account_response(request, self.get_object(request, user_id))


@method_decorator(never_cache, name='dispatch')
class AdminSponsorDetailView(APIView):
    permission_classes = [IsAdminUser, MFAEnrolled]

    def get_object(self, user_id):
        return get_object_or_404(
            get_user_model().objects.select_related('sponsor_account__company'),
            pk=user_id,
            is_staff=False,
            sponsor_account__isnull=False,
        )

    def get(self, request, user_id):
        return Response(AdminSponsorDetailSerializer(self.get_object(user_id)).data)

    def patch(self, request, user_id):
        user = self.get_object(user_id)
        error = deactivation_password_error(request, user)
        if error:
            return error
        serializer = AdminSponsorDetailSerializer(
            user,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


    def delete(self, request, user_id):
        return delete_account_response(request, self.get_object(user_id))


@method_decorator(never_cache, name='dispatch')
class AdminDriverDetailView(APIView):
    permission_classes = [IsAdminUser, MFAEnrolled]

    def get_object(self, user_id):
        return get_object_or_404(
            get_user_model().objects.select_related('driver_profile'),
            pk=user_id,
            is_staff=False,
            driver_profile__isnull=False,
        )

    def serializer(self, *args, **kwargs):
        kwargs['context'] = {'request': self.request}
        return AdminDriverDetailSerializer(*args, **kwargs)

    def get(self, request, user_id):
        return Response(self.serializer(self.get_object(user_id)).data)

    def patch(self, request, user_id):
        user = self.get_object(user_id)
        error = deactivation_password_error(request, user)
        if error:
            return error
        serializer = self.serializer(user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


    def delete(self, request, user_id):
        return delete_account_response(request, self.get_object(user_id))


def _driver_user(user_id):
    return get_object_or_404(
        get_user_model().objects.select_related('driver_profile'),
        pk=user_id,
        is_staff=False,
        driver_profile__isnull=False,
    )


@method_decorator(never_cache, name='dispatch')
class AdminDriverSponsorAssignView(APIView):
    """Add a driver to one or more sponsors; each is approved immediately."""

    permission_classes = [IsAdminUser, MFAEnrolled]

    def post(self, request, user_id):
        user = _driver_user(user_id)
        serializer = AdminDriverSponsorAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        admin_assign_sponsors(
            driver=user.driver_profile,
            sponsors=serializer.validated_data['sponsor_ids'],
            changed_by_user=request.user,
        )
        return Response(AdminDriverDetailSerializer(user, context={'request': request}).data)


@method_decorator(never_cache, name='dispatch')
class AdminDriverSponsorRemoveView(APIView):
    """End one of a driver's memberships, with a reason; the others are untouched."""

    permission_classes = [IsAdminUser, MFAEnrolled]

    def post(self, request, user_id, sponsor_id):
        user = _driver_user(user_id)
        serializer = AdminDriverSponsorRemoveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            admin_remove_sponsor(
                driver=user.driver_profile,
                sponsor_id=sponsor_id,
                changed_by_user=request.user,
                reason=serializer.validated_data.get('reason'),
            )
        except DriverMembershipError as error:
            response_status = (
                status.HTTP_404_NOT_FOUND
                if error.code == 'membership_not_found'
                else status.HTTP_400_BAD_REQUEST
            )
            return Response({error.field: [error.message]}, status=response_status)
        return Response(AdminDriverDetailSerializer(user, context={'request': request}).data)
