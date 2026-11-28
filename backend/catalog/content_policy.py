"""Keep provider products suitable for a general audience (roughly a G or PG rating).

The public demo API has no content rating, so this is a conservative stand-in:
a product must be in a known family-friendly category, and its title and
description must not mention adult, weapon, drug, alcohol, or tobacco terms.
"""

import re

from rest_framework import status
from rest_framework.exceptions import APIException

# Fake Store API categories. Anything new or missing is refused until reviewed.
ALLOWED_CATEGORIES = frozenset({"men's clothing", "women's clothing", 'jewelery', 'electronics'})

BLOCKED_TERMS = (
    # Adult content
    'sex', 'sexy', 'sexual', 'nude', 'nudity', 'naked', 'erotic', 'porn', 'pornographic',
    'xxx', 'adult', 'lingerie', 'fetish', 'bdsm', 'condom', 'vibrator', 'stripper',
    # Weapons and violence
    'gun', 'firearm', 'rifle', 'pistol', 'shotgun', 'ammo', 'ammunition', 'weapon',
    'explosive', 'grenade', 'gore', 'kill', 'murder',
    # Drugs, alcohol, and tobacco
    'drug', 'cannabis', 'marijuana', 'weed', 'cbd', 'thc', 'cocaine', 'heroin', 'meth',
    'alcohol', 'beer', 'wine', 'liquor', 'vodka', 'whiskey', 'tequila', 'rum',
    'tobacco', 'cigarette', 'cigar', 'nicotine', 'vape', 'vaping', 'hookah',
    # Gambling
    'casino', 'gambling',
)
# Whole words only (with simple plurals), so "unisex" or "Rumba" never match.
_BLOCKED = re.compile(
    r'\b(?:' + '|'.join(map(re.escape, BLOCKED_TERMS)) + r')(?:s|es)?\b', re.IGNORECASE
)

GENERAL_AUDIENCE_MESSAGE = 'This product isn’t available because it may not suit a general audience.'


class ProductNotGeneralAudience(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = GENERAL_AUDIENCE_MESSAGE
    default_code = 'not_general_audience'


def is_general_audience(raw):
    """Whether a raw provider product may be shown to sponsors and their drivers."""
    if not isinstance(raw, dict):
        return False
    category = str(raw.get('category') or '').strip().casefold()
    if category not in ALLOWED_CATEGORIES:
        return False
    text = f"{raw.get('title') or ''} {raw.get('description') or ''}"
    return _BLOCKED.search(text) is None
