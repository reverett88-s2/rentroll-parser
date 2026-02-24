"""Synonym dictionary for rent-roll header mapping.

Each key is a canonical target field name.
The value is an ordered list of header aliases (case-insensitive, partial-match).
Earlier entries have higher priority.

Usage:
    from rentroll_parser.mapping.synonyms import SYNONYMS, find_header

    idx = find_header("Market Rent", SYNONYMS["market_rent"])
"""

from __future__ import annotations

import re
from typing import Optional


# ═══════════════════════════════════════════════════════════════════════════════
# Synonym table
# ═══════════════════════════════════════════════════════════════════════════════

SYNONYMS: dict[str, list[str]] = {
    # ── Unit identification ──────────────────────────────────────────────────
    "unit_id": [
        "unit #", "unit#", "unit id", "unit_id", "unit number", "unit no.",
        "unit no", "unit", "apt #", "apt#", "apt id", "apt number", "apt no",
        "apartment #", "apartment", "suite #", "suite", "door #",
        "bldg-unit", "bldg/unit", "unitid", "unit_number",
    ],
    "building": [
        "building #", "building no", "building", "bldg #", "bldg no", "bldg",
        "property #", "property", "phase", "section", "tower",
    ],

    # ── Physical attributes ──────────────────────────────────────────────────
    "floorplan": [
        "floor plan", "floorplan", "floor_plan", "plan name", "plan type",
        "unit type", "unit style", "type", "style", "model", "fp", "plan",
        "planid", "plan id", "unit plan", "unit mix",
    ],
    "beds": [
        "beds", "bedrooms", "br", "bd", "bedroom",
        "bed count", "# beds", "no. beds", "no beds", "num beds",
    ],
    "baths": [
        "baths", "bathrooms", "ba", "bath", "bathroom",
        "bath count", "# baths", "no. baths", "no baths", "num baths",
    ],
    "sqft": [
        "sqft", "sq ft", "sq. ft.", "sq ft.", "square feet", "square footage",
        "sf", "unit sqft", "unit sf", "unit sq ft", "net sf",
        "rentable sf", "rentable sqft", "size", "area", "avg sqft",
        "unit size", "floor area",
    ],

    # ── Tenant / occupancy ───────────────────────────────────────────────────
    "unit_status": [
        "unit/lease status", "unit status", "occupancy status", "status",
        "occ/vac", "occ", "vacancy", "occupancy", "unit occ",
    ],
    "tenant_name": [
        "tenant name", "resident name", "current tenant", "occupant name",
        "tenant", "resident", "name", "lessee", "renter", "occupant",
    ],

    # ── Lease dates ──────────────────────────────────────────────────────────
    "lease_start": [
        "lease start date", "lease start", "lease from", "lease begin",
        "lease commencement", "commencement date", "lease effective",
        "start date", "lease in",
    ],
    "lease_end": [
        "lease end date", "lease end", "lease to", "lease expiration",
        "expiration date", "lease expire", "lease exp", "expiry",
        "end date", "maturity date", "lease maturity",
    ],
    "move_in": [
        "move in date", "move-in date", "move in", "move-in", "movein",
        "moved in", "original move in", "first move in",
    ],
    "move_out": [
        "move out date", "move-out date", "expected move out",
        "move out", "move-out", "moveout", "vacate date",
    ],
    "lease_status": [
        "lease status", "resident status", "tenant status", "res status",
        "current status", "occupancy status", "status",
    ],

    # ── Money: market / asking ───────────────────────────────────────────────
    "market_rent": [
        "market rent", "market rate", "market + addl.", "market + addl",
        "asking rent", "gross market rent", "mkt rent", "market",
    ],

    # ── Charge columns (these map to ChargeLine records) ────────────────────
    "base_rent": [
        "base rent", "contract rent", "lease rent", "scheduled rent",
        "in place rent", "in-place rent", "actual rent", "current rent",
        "monthly rent", "rent", "rnta", "rnt",
        # avoid matching "Market Rent" — order matters
    ],
    "concession": [
        "concession", "concessions", "rent concession", "lease incentive",
        "free rent", "move in concession", "move-in concession",
        "conc", "discount",
    ],
    "pet_rent": [
        "pet rent", "pet fee", "pet charge", "petrent", "mpet",
        "pet", "animal fee",
    ],
    "parking": [
        "parking fee", "parking charge", "parking rent",
        "garage fee", "garage rent", "garage charge",
        "carport fee", "carport rent", "covered parking",
        "parking", "garage", "carport", "carp",
    ],
    "storage": [
        "storage fee", "storage charge", "storage rent",
        "storage", "stor",
    ],
    "amenity": [
        "amenity fee", "amenities fee", "amenity charge",
        "amenities", "amenity", "amty", "clubamty", "amentech",
        "club fee",
    ],
    "utility": [
        "water", "electric", "electricity", "gas", "sewer",
        "trash", "valet trash", "pest control", "pest",
        "rubs", "utility reimbursement", "utilities",
        "vtrash", "utrash", "pestfee",
    ],
    "mtm_premium": [
        "mtm premium", "month-to-month premium", "month to month fee",
        "mtm fee", "mtm",
    ],
    "other_income": [
        "other income", "other charges", "other fees", "miscellaneous",
        "misc", "other", "extra",
    ],
    "deposit": [
        "security deposit", "deposit", "pet deposit", "move-in fee",
        "admin fee", "application fee",
    ],
    "delinquency": [
        "delinquency", "balance", "past due", "delinquent", "arrears",
        "amount owed",
    ],
}

# ── Matching helpers ───────────────────────────────────────────────────────────

def _normalise(s: str) -> str:
    """Lowercase, collapse whitespace, strip punctuation for comparison."""
    return re.sub(r"\s+", " ", s.lower().strip().replace(".", "").replace("#", ""))


def match_score(header: str, aliases: list[str]) -> float:
    """Return a match score (0–1) between a header and an alias list.

    Exact normalised match → 1.0
    Alias contained in header → 0.7
    Header contained in alias → 0.5
    """
    h_norm = _normalise(header)
    best = 0.0
    for alias in aliases:
        a_norm = _normalise(alias)
        if h_norm == a_norm:
            return 1.0
        if a_norm in h_norm:
            best = max(best, 0.7)
        elif h_norm in a_norm and len(h_norm) >= 3:
            best = max(best, 0.5)
    return best


def find_header(
    target_field: str,
    available_headers: list[str],
    min_score: float = 0.4,
) -> Optional[tuple[str, float]]:
    """Find the best matching header for a target field.

    Returns (matched_header, score) or None if no match above min_score.
    """
    aliases = SYNONYMS.get(target_field, [])
    if not aliases:
        return None

    best_header: Optional[str] = None
    best_score = 0.0

    for h in available_headers:
        score = match_score(h, aliases)
        if score > best_score:
            best_score = score
            best_header = h

    if best_score >= min_score and best_header is not None:
        return best_header, best_score
    return None


def build_field_map(
    available_headers: list[str],
    min_score: float = 0.4,
) -> dict[str, tuple[str, float]]:
    """Map every target field to the best available header.

    Returns {target_field: (header, score)} for fields that have a match.
    Ensures each header is assigned to at most one target field (greedy).
    """
    candidates: list[tuple[float, str, str]] = []   # (score, target, header)

    for target in SYNONYMS:
        result = find_header(target, available_headers, min_score=min_score)
        if result:
            header, score = result
            candidates.append((score, target, header))

    # Sort by score descending; assign greedily
    candidates.sort(key=lambda c: -c[0])
    used_headers: set[str] = set()
    used_targets: set[str] = set()
    mapping: dict[str, tuple[str, float]] = {}

    for score, target, header in candidates:
        if target in used_targets or header in used_headers:
            continue
        mapping[target] = (header, score)
        used_targets.add(target)
        used_headers.add(header)

    return mapping
