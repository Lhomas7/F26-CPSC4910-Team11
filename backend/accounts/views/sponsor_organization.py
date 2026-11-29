import logging

from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..models import SponsorAccount as SponsorAccountModel
from ..models import SponsorCompany
from ..permissions import DriverOrSponsor, MFAEnrolled, SponsorAccount
from ..serializers import (
    SponsorOrganizationSerializer,
    SponsorPointLimitsSerializer,
    SponsorPricingSerializer,
    SponsorTeamMemberCreateSerializer,
    SponsorTeamMemberSerializer,
    SponsorTeamMemberStatusSerializer,
)
from ..services import get_account_type
from ..services.bulk_upload import create_invited_user, send_invitations_in_background
from ..services.reauth import current_password_error

logger = logging.getLogger(__name__)


def refuse_while_viewing_as(request, action):
    """Refuse a change an administrator viewing as a sponsor must not make.

    Used only for team membership and bulk uploads. An administrator viewing as
    a sponsor can otherwise run the sponsor's program, and each change is
    audited by AdminImpersonationMiddleware.
    """
    if getattr(request, 'impersonation_active', False):
        raise PermissionDenied(f'Stop viewing as this user before {action}.')


@method_decorator(never_cache, name='dispatch')
class SponsorOrganizationView(APIView):
    """The details of a sponsor organization, as shown to its drivers.

    A sponsor reads and edits their own organization. A driver can read the
    organization they are shopping with, so they know more about their sponsor.
    """

    permission_classes = [IsAuthenticated, DriverOrSponsor, MFAEnrolled]

    def get_permissions(self):
        if self.request.method not in SAFE_METHODS:
            return [IsAuthenticated(), SponsorAccount(), MFAEnrolled()]
        return super().get_permissions()

    def get_company(self):
        user = self.request.user
        if get_account_type(user) == 'sponsor':
            return user.sponsor_account.company
        from drivers.active_sponsor import display_sponsor_id

        sponsor_id = display_sponsor_id(user.driver_profile, self.request.session)
        if sponsor_id is None:
            raise NotFound('You are not linked to a sponsor organization yet.')
        return SponsorCompany.objects.get(pk=sponsor_id)

    def get(self, request):
        return Response(SponsorOrganizationSerializer(self.get_company()).data)

    def patch(self, request):
        serializer = SponsorOrganizationSerializer(
            self.get_company(), data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


@method_decorator(never_cache, name='dispatch')
class SponsorPricingView(APIView):
    """The sponsor's own point exchange rate: how many points one US dollar costs.

    Catalog point prices are derived from it at read time, so a change applies
    to every product at once. Drivers see the rate only through the catalog.
    """

    permission_classes = [IsAuthenticated, SponsorAccount, MFAEnrolled]

    def get(self, request):
        return Response(SponsorPricingSerializer(request.user.sponsor_account.company).data)

    def patch(self, request):
        company = request.user.sponsor_account.company
        serializer = SponsorPricingSerializer(company, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        logger.info(
            'Sponsor user %s set company %s to %s points per dollar.',
            request.user.pk,
            company.pk,
            company.points_per_dollar,
        )
        return Response(serializer.data)


@method_decorator(never_cache, name='dispatch')
class SponsorPointLimitsView(APIView):
    """The sponsor's own bounds on a single point award or deduction."""

    permission_classes = [IsAuthenticated, SponsorAccount, MFAEnrolled]

    def get(self, request):
        return Response(SponsorPointLimitsSerializer(request.user.sponsor_account.company).data)

    def patch(self, request):
        company = request.user.sponsor_account.company
        serializer = SponsorPointLimitsSerializer(company, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        logger.info(
            'Sponsor user %s set company %s point limits to %s-%s.',
            request.user.pk,
            company.pk,
            company.min_points_per_transaction,
            company.max_points_per_transaction,
        )
        return Response(serializer.data)


class SponsorTeamMixin:
    """Sponsor users manage the other sponsor users in their own company only."""

    permission_classes = [IsAuthenticated, SponsorAccount, MFAEnrolled]

    def team_queryset(self, request):
        company = request.user.sponsor_account.company
        # Staff accounts are administrators, even if they also hold a sponsor
        # record, so they are never part of a company's team.
        return (
            get_user_model()
            .objects.filter(
                sponsor_account__company=company,
                is_staff=False,
                is_superuser=False,
            )
            .select_related('sponsor_account')
        )


@method_decorator(never_cache, name='dispatch')
class SponsorTeamListView(SponsorTeamMixin, APIView):
    def get(self, request):
        members = sorted(
            self.team_queryset(request),
            key=lambda user: (
                not user.is_active,
                (user.get_full_name() or user.get_username()).casefold(),
            ),
        )
        return Response(
            SponsorTeamMemberSerializer(members, many=True, context={'request': request}).data
        )

    def post(self, request):
        """Add a sponsor user to this company; they choose a password from an emailed link."""
        refuse_while_viewing_as(request, 'adding a teammate')
        serializer = SponsorTeamMemberCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if email_in_use(data['email']):
            return Response(
                {'email': ['An account with this email address already exists.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
        # Adding someone who can run the program is confirmed like turning one off.
        error = current_password_error(request.user, data.get('current_password'))
        if error:
            return error

        company = request.user.sponsor_account.company
        with transaction.atomic():
            member = create_invited_user(data, actor=request.user)
            SponsorAccountModel.objects.create(user=member, company=company)
            transaction.on_commit(
                lambda: send_invitations_in_background([(member, company.name, 'sponsor')])
            )
        logger.info('Sponsor user %s added sponsor user %s.', request.user.pk, member.pk)
        return Response(
            SponsorTeamMemberSerializer(member, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )


def email_in_use(email, *, exclude=None):
    users = get_user_model().objects.filter(email__iexact=email)
    if exclude is not None:
        users = users.exclude(pk=exclude.pk)
    return users.exists()


@method_decorator(never_cache, name='dispatch')
class SponsorTeamMemberView(SponsorTeamMixin, APIView):
    http_method_names = ['patch', 'options']

    def patch(self, request, user_id):
        refuse_while_viewing_as(request, "changing a teammate's account")
        serializer = SponsorTeamMemberStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        is_active = data.get('is_active', None)

        # Another company's sponsor, an administrator, and an unknown id all
        # look the same, so this cannot be used to explore other organizations.
        member = get_object_or_404(self.team_queryset(request), pk=user_id)
        if member.pk == request.user.pk and is_active is not None:
            return Response(
                {
                    'code': 'cannot_change_self',
                    'detail': "You can't turn off your own account. Ask another sponsor at "
                    'your company to do it.',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        email = data.get('email')
        email_changed = email is not None and email.casefold() != (member.email or '').casefold()
        if email_changed and email_in_use(email, exclude=member):
            return Response(
                {'email': ['An account with this email address already exists.']},
                status=status.HTTP_400_BAD_REQUEST,
            )
        status_changed = is_active is not None and member.is_active != is_active
        if status_changed or email_changed:
            # Turning an account off or on changes who can sign in, and the email
            # decides who can reset its password, so the sponsor confirms it is
            # really them (counts toward the sign-in lockout).
            error = current_password_error(request.user, data.get('current_password'))
            if error:
                return error

        changed = [
            field
            for field in ('first_name', 'last_name')
            if field in data and data[field] != getattr(member, field)
        ]
        for field in changed:
            setattr(member, field, data[field])
        if email_changed:
            member.email = email
            changed.append('email')
        if status_changed:
            member.is_active = is_active
            changed.append('is_active')
        if changed:
            member.save(update_fields=changed)
        if status_changed:
            logger.info(
                'Sponsor user %s %s sponsor user %s.',
                request.user.pk,
                'reactivated' if is_active else 'deactivated',
                member.pk,
            )

        return Response(SponsorTeamMemberSerializer(member, context={'request': request}).data)
