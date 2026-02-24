"""Core type aliases, enums, and constants shared across the pipeline."""

from __future__ import annotations

from enum import Enum
from typing import Any


class UnitStatus(str, Enum):
    OCCUPIED = "occupied"
    VACANT   = "vacant"
    UNKNOWN  = "unknown"


class LeaseStatus(str, Enum):
    CURRENT   = "current"
    NOTICE    = "notice"
    MTM       = "mtm"          # month-to-month
    APPLICANT = "applicant"
    FORMER    = "former"
    UNKNOWN   = "unknown"


class ChargeCategory(str, Enum):
    BASE_RENT    = "base_rent"
    PET_RENT     = "pet_rent"
    PARKING      = "parking"
    STORAGE      = "storage"
    AMENITY      = "amenity"
    RUBS         = "rubs"          # ratio utility billing
    UTILITY      = "utility"
    CONCESSION   = "concession"
    DELINQUENCY  = "delinquency"
    MTM_PREMIUM  = "mtm_premium"
    DEPOSIT      = "deposit"
    OTHER_INCOME = "other_income"
    UNKNOWN      = "unknown"


class Confidence(float, Enum):
    HIGH   = 1.0
    MEDIUM = 0.7
    LOW    = 0.4
    NONE   = 0.0


# Mapping confidence thresholds
MIN_CONFIDENCE_TO_USE = 0.3      # below this → leave null and warn
MIN_CONFIDENCE_FOR_TOTALS = 0.7  # below this → skip from total reconciliation

# Money sanity bounds (monthly, USD)
MONEY_SUSPICIOUS_HIGH = 50_000.0
MONEY_SUSPICIOUS_LOW  = -10_000.0

# Keyword sets used in multiple modules
UNIT_STATUS_OCCUPIED_TOKENS = frozenset({
    "occupied", "occ", "current", "leased", "rented",
    "notice", "notice to vacate", "ntv", "month-to-month", "mtm",
})
UNIT_STATUS_VACANT_TOKENS = frozenset({
    "vacant", "vac", "v", "empty", "unoccupied", "available", "down",
    "model", "admin", "office", "employee",
})
