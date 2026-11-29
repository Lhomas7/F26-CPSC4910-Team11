from django.urls import path

from .views import (
    CartCheckoutView,
    CartItemsView,
    CartItemView,
    CartView,
    CatalogBrowseView,
    SponsorProductAvailabilityView,
    SponsorProductCreateView,
)
from .views.cart import CartReviewView, CheckoutCancellationView, RedemptionLookupView
from .views.products import (
    SponsorProductDetailView,
    SponsorProductFeaturedView,
    SponsorProviderImportView,
    SponsorProviderProductView,
    SponsorProviderRefreshView,
    SponsorProviderSearchView,
)
from .views.purchases import (
    DriverPurchaseCancelView,
    DriverPurchaseDetailView,
    DriverPurchaseHistoryView,
    SponsorPurchaseCancelView,
    SponsorPurchaseDetailView,
    SponsorPurchaseHistoryView,
    SponsorPurchaseStatusView,
)

app_name = 'catalog'

urlpatterns = [
    path('catalog/', CatalogBrowseView.as_view(), name='browse'),
    path('sponsor/catalog/provider/products/', SponsorProviderSearchView.as_view(), name='sponsor-provider-search'),
    path('sponsor/catalog/provider/products/<int:product_id>/', SponsorProviderProductView.as_view(), name='sponsor-provider-product'),
    path('sponsor/catalog/provider/products/<int:product_id>/import/', SponsorProviderImportView.as_view(), name='sponsor-provider-import'),
    path('sponsor/catalog/products/<int:product_id>/refresh/', SponsorProviderRefreshView.as_view(), name='sponsor-provider-refresh'),
    path('cart/', CartView.as_view(), name='cart'),
    path('purchases/', DriverPurchaseHistoryView.as_view(), name='purchase-history'),
    path('purchases/<int:pk>/', DriverPurchaseDetailView.as_view(), name='purchase-detail'),
    path(
        'purchases/<int:pk>/cancel/', DriverPurchaseCancelView.as_view(), name='purchase-cancel'
    ),
    path(
        'sponsor/drivers/<int:driver_id>/purchases/',
        SponsorPurchaseHistoryView.as_view(),
        name='sponsor-purchase-history',
    ),
    path(
        'sponsor/drivers/<int:driver_id>/purchases/<int:pk>/',
        SponsorPurchaseDetailView.as_view(),
        name='sponsor-purchase-detail',
    ),
    path(
        'sponsor/drivers/<int:driver_id>/purchases/<int:pk>/cancel/',
        SponsorPurchaseCancelView.as_view(),
        name='sponsor-purchase-cancel',
    ),
    path(
        'sponsor/drivers/<int:driver_id>/purchases/<int:pk>/status/',
        SponsorPurchaseStatusView.as_view(),
        name='sponsor-purchase-status',
    ),
    path('cart/items/', CartItemsView.as_view(), name='cart-items'),
    path('cart/items/<int:product_id>/', CartItemView.as_view(), name='cart-item'),
    path('cart/checkout/', CartCheckoutView.as_view(), name='cart-checkout'),
    path('cart/review/', CartReviewView.as_view(), name='cart-review'),
    path('cart/redemptions/by-key/<uuid:key>/', RedemptionLookupView.as_view(), name='redemption-lookup'),
    path('cart/checkout/<uuid:key>/cancel/', CheckoutCancellationView.as_view(), name='checkout-cancel'),
    path(
        'sponsor/catalog/products/',
        SponsorProductCreateView.as_view(),
        name='sponsor-product-create',
    ),
    path(
        'sponsor/catalog/products/<int:product_id>/',
        SponsorProductDetailView.as_view(),
        name='sponsor-product-detail',
    ),
    path(
        'sponsor/catalog/products/<int:product_id>/availability/',
        SponsorProductAvailabilityView.as_view(),
        name='sponsor-product-availability',
    ),
    path(
        'sponsor/catalog/products/<int:product_id>/featured/',
        SponsorProductFeaturedView.as_view(),
        name='sponsor-product-featured',
    ),
]
