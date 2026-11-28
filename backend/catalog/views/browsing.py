from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from accounts.permissions import MFAEnrolled
from catalog.serializers import CatalogBrowseProductSerializer
from catalog.services import browse_catalog


MAX_SEARCH_LENGTH = 100
# Filters only narrow the catalog browse_catalog() already scoped to the
# caller's organization; none of them can choose which organization.
ALLOWED_PARAMS = {'page', 'page_size', 'q', 'availability', 'featured'}
AVAILABILITY_FILTERS = {'available': True, 'unavailable': False}


def filter_catalog_products(products, params):
    """Narrow a catalog by product name, availability and featured, before it is paged."""
    featured = params.get('featured', '').strip()
    if featured and featured != 'true':
        raise ValidationError(
            {'featured': 'Use featured=true for featured products, or leave it out for all.'}
        )
    if featured:
        products = products.filter(is_featured=True)
    availability = params.get('availability', '').strip()
    if availability and availability not in AVAILABILITY_FILTERS:
        raise ValidationError(
            {'availability': 'Choose available or unavailable, or leave it blank for all.'}
        )
    if availability:
        products = products.filter(is_available=AVAILABILITY_FILTERS[availability])
    query = ' '.join(params.get('q', '').split())
    if len(query) > MAX_SEARCH_LENGTH:
        raise ValidationError(
            {'q': f'Search terms must be {MAX_SEARCH_LENGTH} characters or fewer.'}
        )
    if query:
        products = products.filter(name__icontains=query)
    return products


class CatalogPagination(PageNumberPagination):
    page_size = 25
    page_size_query_param = 'page_size'
    max_page_size = 100


@method_decorator(never_cache, name='dispatch')
class CatalogBrowseView(APIView):
    permission_classes = [IsAuthenticated, MFAEnrolled]

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        if isinstance(exc, PermissionDenied):
            # Clients can distinguish pending/unassigned guidance from outages
            # without parsing English messages or treating a denial as empty.
            response.data['code'] = exc.get_codes()
        return response

    def get(self, request):
        listing = browse_catalog(user=request.user, session=request.session)
        # Ownership filters are intentionally not part of this contract.
        unknown = request.query_params.keys() - ALLOWED_PARAMS
        if unknown:
            raise ValidationError(
                {key: 'This query parameter is not supported.' for key in sorted(unknown)}
            )
        products = filter_catalog_products(listing.products, request.query_params)
        paginator = CatalogPagination()
        page = paginator.paginate_queryset(products, request, view=self)
        rate = listing.sponsor.points_per_dollar
        response = paginator.get_paginated_response(
            CatalogBrowseProductSerializer(
                page,
                many=True,
                context={
                    'points_per_dollar': rate,
                    'point_balance': listing.point_balance,
                    'cart_product_ids': listing.cart_product_ids,
                },
            ).data
        )
        response.data.update(
            {
                'sponsor': {'id': listing.sponsor.pk, 'name': listing.sponsor.name},
                'point_balance': listing.point_balance,
                'pricing': {'status': 'configured', 'points_per_dollar': rate},
            }
        )
        return response
