"""Normalization functions: parse raw cell strings into typed canonical values.

Each function returns a typed value (or None) and never raises.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Optional

from ..utils.dates import parse_date
from ..utils.money import parse_money
from ..utils.types import (
    ChargeCategory, LeaseStatus, UnitStatus,
    UNIT_STATUS_OCCUPIED_TOKENS, UNIT_STATUS_VACANT_TOKENS,
)


# ── Beds / baths ──────────────────────────────────────────────────────────────

# Matches patterns like "2", "2BR", "2/1", "2x1", "2-1", "2 bed", "studio"
_BEDS_RE = re.compile(r"^(\d+)\s*(?:br|bd|bed|bedroom)?", re.I)
_BEDS_BATHS_RE = re.compile(r"(\d+)\s*[/x\-]\s*(\d+(?:\.\d+)?)", re.I)
_STUDIO_RE = re.compile(r"\bstudio\b", re.I)
_BATHS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:ba|bath|bathroom)", re.I)


def parse_beds(value: object) -> Optional[int]:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None

    if _STUDIO_RE.search(s):
        return 0

    # "2/1" or "2x1" or "2-1" (beds/baths format)
    m = _BEDS_BATHS_RE.search(s)
    if m:
        try:
            return int(float(m.group(1)))
        except ValueError:
            pass

    m = _BEDS_RE.match(s)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            pass

    try:
        return int(float(s))
    except (ValueError, TypeError):
        return None


def parse_baths(value: object) -> Optional[float]:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None

    # "2/1" or "2x1" format — second group is baths
    m = _BEDS_BATHS_RE.search(s)
    if m:
        try:
            return float(m.group(2))
        except ValueError:
            pass

    m = _BATHS_RE.search(s)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            pass

    try:
        return float(s)
    except (ValueError, TypeError):
        return None


# ── Square footage ─────────────────────────────────────────────────────────────

def parse_sqft(value: object) -> Optional[int]:
    if value is None:
        return None
    s = str(value).strip().replace(",", "")
    m = re.search(r"(\d+(?:\.\d+)?)", s)
    if m:
        try:
            return int(float(m.group(1)))
        except ValueError:
            pass
    return None


# ── Unit status ───────────────────────────────────────────────────────────────

def parse_unit_status(value: object) -> UnitStatus:
    if value is None:
        return UnitStatus.UNKNOWN
    s = str(value).strip().lower()
    if any(tok in s for tok in UNIT_STATUS_OCCUPIED_TOKENS):
        return UnitStatus.OCCUPIED
    if any(tok in s for tok in UNIT_STATUS_VACANT_TOKENS):
        return UnitStatus.VACANT
    return UnitStatus.UNKNOWN


# ── Lease status ──────────────────────────────────────────────────────────────

_LEASE_STATUS_MAP: list[tuple[tuple[str, ...], LeaseStatus]] = [
    (("notice", "ntv", "notice to vacate"),             LeaseStatus.NOTICE),
    (("month-to-month", "mtm", "m2m", "month to month"), LeaseStatus.MTM),
    (("applicant", "prospect", "pending"),               LeaseStatus.APPLICANT),
    (("former", "previous", "past", "moved out"),        LeaseStatus.FORMER),
    (("current", "occupied", "leased", "rented"),        LeaseStatus.CURRENT),
]


def parse_lease_status(value: object) -> LeaseStatus:
    if value is None:
        return LeaseStatus.UNKNOWN
    s = str(value).strip().lower()
    for tokens, status in _LEASE_STATUS_MAP:
        if any(t in s for t in tokens):
            return status
    return LeaseStatus.UNKNOWN


# ── Charge category ───────────────────────────────────────────────────────────

# Map from synonym target field names to ChargeCategory
_TARGET_TO_CATEGORY: dict[str, ChargeCategory] = {
    "base_rent":   ChargeCategory.BASE_RENT,
    "pet_rent":    ChargeCategory.PET_RENT,
    "parking":     ChargeCategory.PARKING,
    "storage":     ChargeCategory.STORAGE,
    "amenity":     ChargeCategory.AMENITY,
    "utility":     ChargeCategory.UTILITY,
    "concession":  ChargeCategory.CONCESSION,
    "mtm_premium": ChargeCategory.MTM_PREMIUM,
    "other_income":ChargeCategory.OTHER_INCOME,
    "deposit":     ChargeCategory.DEPOSIT,
    "delinquency": ChargeCategory.DELINQUENCY,
}

# Also detect RUBS by header/description keywords
_RUBS_RE = re.compile(r"\brubs?\b|ratio\s*utility|utility\s*reimburs", re.I)


def category_for_target(target_field: str, header: str = "") -> ChargeCategory:
    """Return a ChargeCategory given a synonym target field name."""
    cat = _TARGET_TO_CATEGORY.get(target_field, ChargeCategory.UNKNOWN)
    if cat == ChargeCategory.UTILITY and _RUBS_RE.search(header):
        return ChargeCategory.RUBS
    return cat


# ── Tenant name ───────────────────────────────────────────────────────────────

_VACANT_NAME_TOKENS = frozenset({"vacant", "empty", "none", "n/a", "unoccupied"})


def is_vacant_name(value: object) -> bool:
    """Return True if the tenant name cell indicates no tenant."""
    if value is None:
        return True
    s = str(value).strip().lower()
    return not s or s in _VACANT_NAME_TOKENS
