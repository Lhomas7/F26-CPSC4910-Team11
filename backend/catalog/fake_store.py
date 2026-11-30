"""Fake Store API product mapping. Its catalog is demo data, not live stock."""

from decimal import Decimal, InvalidOperation

from rest_framework.exceptions import ValidationError

from catalog.content_policy import ProductNotGeneralAudience, is_general_audience
from catalog.providers import ProductProviderClient, ProductProviderError
from catalog.serializers import ProductCreateSerializer

PROVIDER_NAME = 'fake_store'


def normalize_product(raw):
    if not isinstance(raw, dict) or isinstance(raw.get('id'), bool) or not isinstance(raw.get('id'), int) or raw['id'] < 1:
        raise ProductProviderError('Provider returned an invalid product ID.')
    try:
        price = Decimal(str(raw['price']))
    except (KeyError, TypeError, InvalidOperation) as exc:
        raise ProductProviderError('Provider returned an invalid product price.') from exc
    serializer = ProductCreateSerializer(data={
        'name': raw.get('title'),
        'description': raw.get('description', ''),
        'image_url': raw.get('image', ''),
        'price_usd': str(price),
    })
    if not serializer.is_valid():
        raise ProductProviderError('Provider returned unusable product details.')
    return {'provider': PROVIDER_NAME, 'external_product_id': str(raw['id']),
            **serializer.validated_data}


def get_product(product_id, *, timeout=None):
    if not isinstance(product_id, int) or product_id < 1:
        raise ValidationError({'product_id': 'Enter a positive product ID.'})
    client = ProductProviderClient() if timeout is None else ProductProviderClient(timeout=timeout)
    raw = client.get_json(f'products/{product_id}')
    product = normalize_product(raw)
    if product['external_product_id'] != str(product_id):
        raise ProductProviderError('Provider returned a different product.')
    # Previews, imports, and refreshes all fetch through here.
    if not is_general_audience(raw):
        raise ProductNotGeneralAudience()
    return product


def list_products():
    """Every general-audience demo product, for sponsors to browse before importing."""
    products = ProductProviderClient().get_json('products')
    if not isinstance(products, list):
        raise ProductProviderError('Provider returned an invalid product list.')
    return [
        normalize_product(raw)
        for raw in products
        if isinstance(raw, dict) and is_general_audience(raw)
    ][:30]


def search_products(query):
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 100:
        raise ValidationError({'q': 'Enter a search term of 1 to 100 characters.'})
    needle = query.casefold().strip()
    return [product for product in list_products() if needle in product['name'].casefold()]
