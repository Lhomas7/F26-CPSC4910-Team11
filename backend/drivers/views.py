import logging

from django.db import transaction
from django.db.models import IntegerField, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import generics, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.middleware import (
    IMPERSONATION_TARGET_KEY,
    begin_impersonation,
    impersonation_details,
)
from accounts.models import DriverNotificationPreferences, SponsorCompany, SponsorDriverAlert
from accounts.permissions import DriverAccount, DriverOrSponsor, MFAEnrolled, SponsorAccount
from accounts.serializers import DriverAlertSettingsSerializer
from accounts.services import get_account_type, get_public_user
from accounts.services.impersonation import sponsor_view_as_eligibility

from .active_sponsor import display_sponsor_id, resolve_active_sponsor_id, set_active_sponsor
from .models import (
    Driver,
    DriverNote,
    DriverSponsorMembership,
    PointTransaction,
    RecurringPointRule,
    SponsorBehavior,
)
from .serializers import (
    ActiveSponsorSerializer,
    BulkPointAdjustmentSerializer,
    DriverMembershipSerializer,
    DriverNoteSerializer,
    DriverRemovalRequestSerializer,
    DriverSerializer,
    DriverSponsorApplySerializer,
    DriverStatusChangeSerializer,
    PointAdjustmentRequestSerializer,
    PointHistorySerializer,
    PointTransactionSerializer,
    RecurringPointRuleSerializer,
    SponsorBehaviorSerializer,
    SponsorDriverAlertSerializer,
    SponsorDriverProfileSerializer,
)
from .services import (
    DriverMembershipError,
    PointAdjustmentError,
    adjust_driver_points,
    apply_to_sponsors,
    approve_driver_application,
    link_driver_to_sponsor,
    remove_driver_from_sponsor,
    undo_point_adjustment,
)

MAX_POINT_HISTORY_LIMIT = 200

logger = logging.getLogger(__name__)


@method_decorator(never_cache, name='dispatch')
class DriverViewSet(viewsets.ReadOnlyModelViewSet):
    """A sponsor's own drivers, and narrowly scoped sponsor actions on them.

    Every record shows only the sponsor's own membership status and points; a
    driver's other sponsors are never revealed. A driver outside the
    organization is a 404. Driver creation, arbitrary updates, and deletion
    deliberately are not router actions. Membership and point changes must use
    the audited domain actions below instead.
    """

    serializer_class = DriverSerializer
    # Drivers read their own sponsors through driver/sponsors/, and admins
    # through the admin user endpoints, so only sponsors use this viewset.
    permission_classes = [IsAuthenticated, SponsorAccount, MFAEnrolled]

    def get_queryset(self):
        company_id = self.request.user.sponsor_account.company_id
        membership = DriverSponsorMembership.objects.filter(
            driver=OuterRef('pk'), sponsor_id=company_id
        )
        sponsor_balance = (
            PointTransaction.objects.filter(driver=OuterRef('pk'), sponsor_id=company_id)
            .values('driver')
            .annotate(total=Sum('point_change'))
            .values('total')
        )
        return (
            Driver.objects.filter(
                memberships__sponsor_id=company_id,
                memberships__status__in=DriverSponsorMembership.ACTIVE_STATUSES,
            )
            .select_related('user')
            .annotate(
                membership_status=Subquery(membership.values('status')[:1]),
                membership_employee_id=Subquery(membership.values('employee_id')[:1]),
                membership_vehicle=Subquery(membership.values('vehicle')[:1]),
                membership_hire_date=Subquery(membership.values('hire_date')[:1]),
                calculated_point_balance=Coalesce(
                    Subquery(sponsor_balance, output_field=IntegerField()),
                    Value(0),
                    output_field=IntegerField(),
                ),
            )
            .order_by('name', 'id')
        )

    def get_serializer_context(self):
        return {**super().get_serializer_context(), 'sponsor': self.request.user.sponsor_account.company}

    @action(detail=True, methods=['get'], url_path='points-timeline')
    def points_timeline(self, request, pk=None):
        """The driver's balance with this sponsor after each change, oldest first.

        Undone changes are left out, matching the balance shown elsewhere, so
        the last point always equals the driver's current balance.
        """
        driver = self.get_object()
        changes = (
            PointTransaction.objects.filter(
                driver=driver, sponsor_id=request.user.sponsor_account.company_id
            )
            .order_by('changed_at', 'id')
            .values_list('changed_at', 'point_change')
        )
        balance = 0
        points = []
        for changed_at, point_change in changes:
            balance += point_change
            points.append(
                {'changed_at': changed_at, 'point_change': point_change, 'balance': balance}
            )
        return Response({'points': points, 'balance': balance})

    @action(detail=True, methods=['post'], url_path='points')
    def points(self, request, pk=None):
        request_serializer = PointAdjustmentRequestSerializer(data=request.data)
        request_serializer.is_valid(raise_exception=True)
        driver = self.get_object()
        try:
            result = adjust_driver_points(
                driver=driver,
                changed_by_user=request.user,
                point_change=request_serializer.validated_data['point_change'],
                reason=request_serializer.validated_data.get('reason'),
            )
        except PointAdjustmentError as error:
            response_status = (
                status.HTTP_403_FORBIDDEN
                if error.code in {'not_sponsor', 'driver_outside_company'}
                else status.HTTP_404_NOT_FOUND
                if error.code == 'driver_not_found'
                else status.HTTP_400_BAD_REQUEST
            )
            return Response(
                {error.field: [error.message]},
                status=response_status,
            )

        return Response(
            {
                'transaction': PointTransactionSerializer(result.transaction).data,
                'balance': result.balance,
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=['post'], url_path='bulk-points')
    def bulk_points(self, request):
        """Award or deduct the same points, for the same reason, for many drivers.

        All or nothing: every driver must be an approved driver of this
        organization, and if any one change is refused (a limit, or too few
        points for a deduction) no driver's points change.
        """
        payload = BulkPointAdjustmentSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        approved = self.get_queryset().filter(
            memberships__sponsor_id=request.user.sponsor_account.company_id,
            memberships__status=DriverSponsorMembership.APPROVED,
        )
        if data['driver_ids'] == 'all':
            drivers = list(approved)
        else:
            drivers = list(approved.filter(pk__in=data['driver_ids']))
            if len(drivers) != len(data['driver_ids']):
                return Response(
                    {'driver_ids': ['Choose only approved drivers in your organization.']},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        if not drivers:
            return Response(
                {'driver_ids': ['Your organization has no approved drivers to adjust.']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        results = []
        try:
            with transaction.atomic():
                for driver in drivers:
                    try:
                        result = adjust_driver_points(
                            driver=driver,
                            changed_by_user=request.user,
                            point_change=data['point_change'],
                            reason=data['reason'],
                        )
                    except PointAdjustmentError as error:
                        error.driver = driver
                        raise
                    results.append(
                        {'driver_id': driver.pk, 'name': driver.name, 'balance': result.balance}
                    )
        except PointAdjustmentError as error:
            message = error.message
            if error.field == 'point_change' and getattr(error, 'driver', None) is not None:
                message = f'{error.driver.name}: {message}'
            return Response(
                {error.field: [message], 'detail': 'No points were changed.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            {'adjusted': len(results), 'results': results}, status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=['patch'])
    def profile(self, request, pk=None):
        """Change a driver's name or phone, or this organization's own details about them."""
        driver = self.get_object()
        serializer = SponsorDriverProfileSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        company_id = request.user.sponsor_account.company_id
        with transaction.atomic():
            locked_driver = Driver.objects.select_for_update().get(pk=driver.pk)
            membership = DriverSponsorMembership.objects.select_for_update().get(
                driver=locked_driver, sponsor_id=company_id
            )
            serializer.save(driver=locked_driver, membership=membership)
        logger.info(
            'Sponsor user %s changed %s for driver %s.',
            request.user.pk,
            ', '.join(sorted(serializer.validated_data)),
            driver.pk,
        )
        return Response(self.get_serializer(self.get_queryset().get(pk=driver.pk)).data)

    def _notes(self, driver):
        company_id = self.request.user.sponsor_account.company_id
        return DriverNote.objects.filter(driver=driver, sponsor_id=company_id).select_related(
            'author'
        )

    @action(detail=True, methods=['get', 'post'])
    def notes(self, request, pk=None):
        """Internal notes the sponsor organization keeps about this driver."""
        driver = self.get_object()
        if request.method == 'GET':
            return Response(
                DriverNoteSerializer(
                    self._notes(driver), many=True, context={'request': request}
                ).data
            )

        serializer = DriverNoteSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        serializer.save(
            driver=driver,
            sponsor_id=request.user.sponsor_account.company_id,
            author=request.user,
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['delete'], url_path=r'notes/(?P<note_id>\d+)')
    def delete_note(self, request, pk=None, note_id=None):
        """Delete a note. Only its author can, so colleagues' context is never lost."""
        note = self._notes(self.get_object()).filter(pk=note_id).first()
        if note is None:
            return Response({'detail': 'That note was not found.'}, status=status.HTTP_404_NOT_FOUND)
        if note.author_id != request.user.pk:
            return Response(
                {'detail': 'Only the sponsor who wrote a note can delete it.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        note.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['get', 'patch'])
    def alerts(self, request, pk=None):
        """The signed-in sponsor's point alert choices for this driver."""
        driver = self.get_object()
        sponsor_account = request.user.sponsor_account
        if request.method == 'GET':
            alert = SponsorDriverAlert.objects.filter(
                sponsor_account=sponsor_account, driver=driver
            ).first()
            return Response(SponsorDriverAlertSerializer(alert or SponsorDriverAlert()).data)

        alert, _ = SponsorDriverAlert.objects.get_or_create(
            sponsor_account=sponsor_account, driver=driver
        )
        serializer = SponsorDriverAlertSerializer(alert, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @action(detail=True, methods=['get'], url_path='notification-preferences')
    def alert_settings(self, request, pk=None):
        """Which alerts this driver has turned on, read-only for their sponsor."""
        preferences = DriverNotificationPreferences.for_driver(self.get_object())
        return Response(DriverAlertSettingsSerializer(preferences).data)

    @action(detail=True, methods=['post'])
    def approve(self, request, pk=None):
        """Approve a pending application to the sponsor's organization."""
        try:
            approve_driver_application(driver=self.get_object(), changed_by_user=request.user)
        except DriverMembershipError as error:
            response_status = (
                status.HTTP_404_NOT_FOUND
                if error.code == 'driver_not_found'
                else status.HTTP_403_FORBIDDEN
            )
            return Response({error.field: [error.message]}, status=response_status)
        return Response(self.get_serializer(self.get_object()).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='remove')
    def remove(self, request, pk=None):
        """Reject a pending driver or drop an approved one; a reason is required."""
        request_serializer = DriverRemovalRequestSerializer(data=request.data)
        request_serializer.is_valid(raise_exception=True)
        driver = self.get_object()
        try:
            record = remove_driver_from_sponsor(
                driver=driver,
                changed_by_user=request.user,
                reason=request_serializer.validated_data.get('reason'),
            )
        except DriverMembershipError as error:
            response_status = (
                status.HTTP_403_FORBIDDEN
                if error.code in {'not_sponsor', 'driver_outside_company'}
                else status.HTTP_404_NOT_FOUND
                if error.code == 'driver_not_found'
                else status.HTTP_400_BAD_REQUEST
            )
            return Response({error.field: [error.message]}, status=response_status)

        return Response(DriverStatusChangeSerializer(record).data, status=status.HTTP_200_OK)

    @action(detail=True, methods=['post'], url_path='view-as')
    def view_as(self, request, pk=None):
        """Start viewing the site as one of this organization's approved drivers.

        The driver's catalog and points stay pinned to this organization for
        the whole session, and every change made is audited against the sponsor.
        """
        if request.session.get(IMPERSONATION_TARGET_KEY):
            return Response(
                {
                    'code': 'view_as_already_active',
                    'detail': 'Stop the current view-as session before starting another.',
                },
                status=status.HTTP_409_CONFLICT,
            )
        driver = self.get_object()
        if driver.user is None:
            return Response(
                {'code': 'view_as_invalid_role', 'detail': 'This driver has no account.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        ineligible = sponsor_view_as_eligibility(request.user, driver.user)
        if ineligible:
            response_status = (
                status.HTTP_403_FORBIDDEN
                if ineligible['code'] == 'view_as_not_your_driver'
                else status.HTTP_400_BAD_REQUEST
            )
            return Response(ineligible, status=response_status)

        begin_impersonation(
            request,
            driver.user,
            'driver',
            sponsor_company_id=request.user.sponsor_account.company_id,
        )
        public_user = get_public_user(driver.user)
        public_user['impersonation'] = impersonation_details(
            request, driver.user, admin=request.user
        )
        return Response(public_user)

    @action(detail=False, methods=['post'])
    def link(self, request):
        try:
            driver = link_driver_to_sponsor(
                username=request.data.get('username'),
                changed_by_user=request.user,
            )
        except DriverMembershipError as error:
            response_status = (
                status.HTTP_403_FORBIDDEN
                if error.code == 'not_sponsor'
                else status.HTTP_404_NOT_FOUND
                if error.code == 'driver_not_found'
                else status.HTTP_400_BAD_REQUEST
            )
            return Response({error.field: error.message}, status=response_status)

        return Response(self.get_serializer(self.get_queryset().get(pk=driver.pk)).data)


@method_decorator(never_cache, name='dispatch')
class PointHistoryView(generics.ListAPIView):
    """Point changes, newest first, scoped to who is asking.

    Drivers see their own history; sponsors see changes their organization
    made, optionally for one driver (?driver=<id>). Admins don't manage points,
    so they're refused. ?limit=<n> returns only the most recent n changes.
    """

    serializer_class = PointHistorySerializer
    permission_classes = [IsAuthenticated, MFAEnrolled]

    def get_queryset(self):
        user = self.request.user
        account_type = get_account_type(user)
        queryset = PointTransaction.objects.select_related(
            'driver', 'sponsor', 'changed_by_user'
        )
        if account_type == 'sponsor':
            queryset = queryset.filter(sponsor=user.sponsor_account.company)
            driver_id = self.request.query_params.get('driver')
            if driver_id:
                if not driver_id.isdigit():
                    return queryset.none()
                queryset = queryset.filter(driver_id=int(driver_id))
        elif account_type == 'driver':
            # Only the active sponsor's points; with none approved, nothing.
            sponsor_id = resolve_active_sponsor_id(user.driver_profile, self.request.session)
            if sponsor_id is None:
                return queryset.none()
            queryset = queryset.filter(driver__user=user, sponsor_id=sponsor_id)
        else:
            raise PermissionDenied('Only drivers and sponsors have point history.')

        limit = self.request.query_params.get('limit')
        if limit and limit.isdigit():
            queryset = queryset[: min(int(limit), MAX_POINT_HISTORY_LIMIT)]
        return queryset

    def get_serializer_context(self):
        return {
            **super().get_serializer_context(),
            'sponsor_view': get_account_type(self.request.user) == 'sponsor',
        }


class PointUndoView(APIView):
    """A sponsor undoes one of their organization's point adjustments.

    The change disappears from history and the balance; the row is kept for
    auditing. Another organization's change looks the same as a missing one.
    """

    permission_classes = [IsAuthenticated, SponsorAccount, MFAEnrolled]

    def post(self, request, pk):
        try:
            balance = undo_point_adjustment(transaction_id=pk, changed_by_user=request.user)
        except PointAdjustmentError as error:
            response_status = (
                status.HTTP_404_NOT_FOUND
                if error.code == 'transaction_not_found'
                else status.HTTP_403_FORBIDDEN
                if error.code == 'not_sponsor'
                else status.HTTP_400_BAD_REQUEST
            )
            return Response(
                {error.field: error.message, 'code': error.code}, status=response_status
            )
        logger.info('Sponsor user %s undid point change %s.', request.user.pk, pk)
        return Response({'id': pk, 'balance': balance})


@method_decorator(never_cache, name='dispatch')
class DriverSponsorsView(APIView):
    """The signed-in driver's own sponsors, each with its own balance.

    Points from different sponsors never mix, so there is deliberately no total.
    """

    permission_classes = [IsAuthenticated, DriverAccount, MFAEnrolled]

    def get(self, request):
        return Response(self.sponsors_payload())

    def sponsors_payload(self):
        driver = self.request.user.driver_profile
        balance = (
            PointTransaction.objects.filter(driver=driver, sponsor=OuterRef('sponsor'))
            .values('sponsor')
            .annotate(total=Sum('point_change'))
            .values('total')
        )
        memberships = (
            driver.memberships.select_related('sponsor')
            .annotate(
                point_balance=Coalesce(
                    Subquery(balance, output_field=IntegerField()),
                    Value(0),
                    output_field=IntegerField(),
                )
            )
            .order_by('sponsor__name', 'sponsor_id')
        )
        return {
            'active_sponsor_id': resolve_active_sponsor_id(driver, self.request.session),
            'memberships': DriverMembershipSerializer(memberships, many=True).data,
        }


class DriverSponsorApplyView(DriverSponsorsView):
    http_method_names = ['post', 'options']

    # Allowed while viewing as a driver, so an administrator can walk through
    # the application; the status change records the administrator as its actor.
    def post(self, request):
        serializer = DriverSponsorApplySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            apply_to_sponsors(
                driver=request.user.driver_profile,
                sponsors=serializer.validated_data['sponsor_ids'],
                changed_by_user=(
                    request.real_user
                    if getattr(request, 'impersonation_active', False)
                    else request.user
                ),
            )
        except DriverMembershipError as error:
            return Response({error.field: error.message}, status=status.HTTP_400_BAD_REQUEST)
        return Response(self.sponsors_payload(), status=status.HTTP_201_CREATED)


class ActiveSponsorView(DriverSponsorsView):
    http_method_names = ['post', 'options']

    # Allowed while viewing as a driver: it only changes which sponsor reads show.
    def post(self, request):
        serializer = ActiveSponsorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not set_active_sponsor(
            request.user.driver_profile, request.session, serializer.validated_data['sponsor_id']
        ):
            # The same answer for any sponsor the driver isn't approved by.
            return Response(
                {
                    'sponsor_id': ['You can only switch to a sponsor that has approved you.'],
                    'code': 'sponsor_not_approved',
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(self.sponsors_payload())


class SponsorBehaviorMixin:
    """Sponsors manage their own organization's example behaviors.

    Drivers may read their active sponsor's list; every write is sponsor-only
    and refused while an admin is viewing as the sponsor.
    """

    serializer_class = SponsorBehaviorSerializer
    permission_classes = [IsAuthenticated, DriverOrSponsor, MFAEnrolled]

    def get_permissions(self):
        if self.request.method not in SAFE_METHODS:
            return [IsAuthenticated(), SponsorAccount(), MFAEnrolled()]
        return super().get_permissions()

    def get_sponsor(self):
        user = self.request.user
        if get_account_type(user) == 'sponsor':
            return user.sponsor_account.company
        sponsor_id = display_sponsor_id(user.driver_profile, self.request.session)
        return SponsorCompany.objects.filter(pk=sponsor_id).first() if sponsor_id else None

    def get_queryset(self):
        sponsor = self.get_sponsor()
        if sponsor is None:
            return SponsorBehavior.objects.none()
        return SponsorBehavior.objects.filter(sponsor=sponsor)

    def get_serializer_context(self):
        return {**super().get_serializer_context(), 'sponsor': self.get_sponsor()}


@method_decorator(never_cache, name='dispatch')
class SponsorBehaviorListView(SponsorBehaviorMixin, generics.ListCreateAPIView):
    def perform_create(self, serializer):
        serializer.save(sponsor=self.get_sponsor())


@method_decorator(never_cache, name='dispatch')
class SponsorBehaviorDetailView(SponsorBehaviorMixin, generics.RetrieveUpdateDestroyAPIView):
    http_method_names = ['get', 'patch', 'delete', 'options']


class RecurringPointRuleMixin:
    """A sponsor's own automatic point awards."""

    serializer_class = RecurringPointRuleSerializer
    permission_classes = [IsAuthenticated, SponsorAccount, MFAEnrolled]

    def get_sponsor(self):
        return self.request.user.sponsor_account.company

    def get_queryset(self):
        return RecurringPointRule.objects.filter(sponsor=self.get_sponsor())

    def get_serializer_context(self):
        return {**super().get_serializer_context(), 'sponsor': self.get_sponsor()}


@method_decorator(never_cache, name='dispatch')
class RecurringPointRuleListView(RecurringPointRuleMixin, generics.ListCreateAPIView):
    def perform_create(self, serializer):
        serializer.save(sponsor=self.get_sponsor(), created_by=self.request.user)


@method_decorator(never_cache, name='dispatch')
class RecurringPointRuleDetailView(RecurringPointRuleMixin, generics.RetrieveUpdateDestroyAPIView):
    http_method_names = ['get', 'patch', 'delete', 'options']
