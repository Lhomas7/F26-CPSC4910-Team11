from django.db.models import Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework import status as http_status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import GenericAPIView
from rest_framework.mixins import ListModelMixin, RetrieveModelMixin
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from accounts.permissions import DriverAccount, MFAEnrolled, SponsorAccount
from catalog.models import Redemption, RedemptionItem
from catalog.serializers.purchases import (
    PurchaseDateFilterSerializer,
    PurchaseHistorySerializer,
    PurchaseStatusSerializer,
)
from catalog.services.purchases import cancel_redemption, set_redemption_status
from drivers.active_sponsor import resolve_active_sponsor_id
from drivers.models import DriverSponsorMembership


class PurchaseHistoryPagination(PageNumberPagination):
    page_size = 25


@method_decorator(never_cache, name='dispatch')
class PurchaseView(GenericAPIView):
    serializer_class = PurchaseHistorySerializer

    def get_queryset(self):
        if not self.request.user.is_active:
            raise PermissionDenied('An active account is required.')
        return (
            Redemption.objects.all()
            .select_related('sale')
            .prefetch_related(Prefetch('items', queryset=RedemptionItem.objects.order_by('pk')))
            .order_by('-completed_at', '-pk')
        )


class DriverPurchaseView(PurchaseView):
    permission_classes = [IsAuthenticated, DriverAccount, MFAEnrolled]

    def get_queryset(self):
        # A driver's completed purchases remain theirs after a sponsor transfer.
        return super().get_queryset().filter(driver__user=self.request.user)


class DriverPurchaseHistoryView(ListModelMixin, DriverPurchaseView):
    pagination_class = PurchaseHistoryPagination

    def get_queryset(self):
        # The list follows the active sponsor; a receipt's detail stays reachable.
        queryset = super().get_queryset()
        sponsor_id = resolve_active_sponsor_id(
            self.request.user.driver_profile, self.request.session
        )
        if sponsor_id is None:
            return queryset.none()
        return queryset.filter(sponsor_id=sponsor_id)

    def get(self, request, *args, **kwargs):
        return self.list(request, *args, **kwargs)


class DriverPurchaseDetailView(RetrieveModelMixin, DriverPurchaseView):
    def get(self, request, *args, **kwargs):
        return self.retrieve(request, *args, **kwargs)


class PurchaseChangeMixin:
    """Shared POST handling: run a change on one order in the caller's scope."""

    def require_visible(self, pk):
        if not self.get_queryset().filter(pk=pk).exists():
            raise Http404

    def order_queryset(self):
        # The plain scope, without list prefetching, so the row can be locked.
        return Redemption.objects.filter(pk__in=self.get_queryset().values('pk'))

    def respond(self, redemption, balance=None):
        redemption = self.get_queryset().get(pk=redemption.pk)
        data = {'purchase': PurchaseHistorySerializer(redemption).data}
        if balance is not None:
            data['point_balance'] = balance
        return Response(data, status=http_status.HTTP_200_OK)

    def cancel(self, request, pk):
        if request.data:
            return Response(
                {'detail': 'Cancellation accepts an empty body.'},
                status=http_status.HTTP_400_BAD_REQUEST,
            )
        self.require_visible(pk)
        redemption, balance = cancel_redemption(
            queryset=self.order_queryset(), redemption_id=pk, actor=request.user
        )
        return self.respond(redemption, balance)


@method_decorator(never_cache, name='dispatch')
class DriverPurchaseCancelView(PurchaseChangeMixin, DriverPurchaseView):
    def post(self, request, pk):
        return self.cancel(request, pk)


class SponsorPurchaseView(PurchaseView):
    permission_classes = [IsAuthenticated, SponsorAccount, MFAEnrolled]

    def get_queryset(self):
        queryset = super().get_queryset()
        company_id = self.request.user.sponsor_account.company_id
        driver_id = self.kwargs['driver_id']
        # Current membership grants access only to purchases made under this company.
        get_object_or_404(
            DriverSponsorMembership.objects.only('pk'),
            driver_id=driver_id,
            sponsor_id=company_id,
            status__in=DriverSponsorMembership.ACTIVE_STATUSES,
        )
        return queryset.filter(driver_id=driver_id, sponsor_id=company_id)


class SponsorPurchaseHistoryView(ListModelMixin, SponsorPurchaseView):
    pagination_class = PurchaseHistoryPagination

    def get_queryset(self):
        queryset = super().get_queryset()
        dates = PurchaseDateFilterSerializer(data=self.request.query_params)
        dates.is_valid(raise_exception=True)
        if 'completed_from' in dates.validated_data:
            queryset = queryset.filter(completed_at__gte=dates.validated_data['completed_from'])
        if 'completed_before' in dates.validated_data:
            queryset = queryset.filter(completed_at__lt=dates.validated_data['completed_before'])
        return queryset

    def get(self, request, *args, **kwargs):
        return self.list(request, *args, **kwargs)


class SponsorPurchaseDetailView(RetrieveModelMixin, SponsorPurchaseView):
    def get(self, request, *args, **kwargs):
        return self.retrieve(request, *args, **kwargs)


@method_decorator(never_cache, name='dispatch')
class SponsorPurchaseCancelView(PurchaseChangeMixin, SponsorPurchaseView):
    def post(self, request, driver_id, pk):
        return self.cancel(request, pk)


@method_decorator(never_cache, name='dispatch')
class SponsorPurchaseStatusView(PurchaseChangeMixin, SponsorPurchaseView):
    def post(self, request, driver_id, pk):
        payload = PurchaseStatusSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        self.require_visible(pk)
        redemption = set_redemption_status(
            queryset=self.order_queryset(),
            redemption_id=pk,
            status=payload.validated_data['status'],
            actor=request.user,
        )
        return self.respond(redemption)
