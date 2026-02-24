"""Unit mix derivation.

Groups canonical units + charges into floorplan-level aggregate metrics.

Grouping priority:
    1) floorplan string (if present on UnitRecord)
    2) (beds, baths) pair
    3) sqft bucket (500 sq-ft buckets)
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from ..mapping.schema import CanonicalOutput, ChargeLine, UnitRecord
from ..utils.types import ChargeCategory, UnitStatus


# ── Output types ───────────────────────────────────────────────────────────────

@dataclass
class UnitMixRow:
    """Metrics for one floorplan group."""
    group_key:      str                    # display label for the group
    grouping_basis: str                    # "floorplan" | "beds_baths" | "sqft_bucket"
    floorplan:      Optional[str]
    beds:           Optional[int]
    baths:          Optional[float]
    sqft_bucket:    Optional[str]          # e.g. "700–799"

    unit_count:     int = 0
    occupied_count: int = 0
    vacant_count:   int = 0
    occupancy_rate: float = 0.0            # occupied / total

    avg_sqft:       Optional[float] = None
    avg_rent:       Optional[Decimal] = None    # base_rent, occupied units only
    min_rent:       Optional[Decimal] = None
    max_rent:       Optional[Decimal] = None
    rent_per_sqft:  Optional[Decimal] = None
    avg_market_rent: Optional[Decimal] = None

    charge_breakdown: dict[str, Optional[Decimal]] = field(default_factory=dict)

    def to_dict(self) -> dict:
        def _dec(v: object) -> object:
            if isinstance(v, Decimal):
                return str(v)
            return v

        return {
            "group_key":      self.group_key,
            "grouping_basis": self.grouping_basis,
            "floorplan":      self.floorplan,
            "beds":           self.beds,
            "baths":          self.baths,
            "sqft_bucket":    self.sqft_bucket,
            "unit_count":     self.unit_count,
            "occupied_count": self.occupied_count,
            "vacant_count":   self.vacant_count,
            "occupancy_rate": round(self.occupancy_rate, 4),
            "avg_sqft":       round(self.avg_sqft, 1) if self.avg_sqft else None,
            "avg_rent":       _dec(self.avg_rent),
            "min_rent":       _dec(self.min_rent),
            "max_rent":       _dec(self.max_rent),
            "rent_per_sqft":  _dec(self.rent_per_sqft),
            "avg_market_rent": _dec(self.avg_market_rent),
            "charge_breakdown": {k: _dec(v) for k, v in self.charge_breakdown.items()},
        }


@dataclass
class UnitMix:
    rows:          list[UnitMixRow] = field(default_factory=list)
    total_units:   int = 0
    total_occupied: int = 0
    overall_occupancy: float = 0.0
    overall_avg_rent:  Optional[Decimal] = None

    def to_dict(self) -> dict:
        return {
            "total_units":      self.total_units,
            "total_occupied":   self.total_occupied,
            "overall_occupancy": round(self.overall_occupancy, 4),
            "overall_avg_rent": str(self.overall_avg_rent) if self.overall_avg_rent else None,
            "rows": [r.to_dict() for r in self.rows],
        }


# ── Key functions ──────────────────────────────────────────────────────────────

def _sqft_bucket(sqft: Optional[int]) -> str:
    if sqft is None or sqft <= 0:
        return "Unknown"
    lo = (sqft // 100) * 100
    return f"{lo}–{lo + 99}"


def _group_key(unit: UnitRecord) -> tuple[str, str, Optional[str], Optional[int], Optional[float], Optional[str]]:
    """Return (group_label, basis, floorplan, beds, baths, sqft_bucket)."""
    fp: Optional[str] = unit.floorplan.value if unit.floorplan.is_present else None
    beds: Optional[int] = unit.beds.value
    baths: Optional[float] = unit.baths.value
    sqft: Optional[int] = unit.sqft.value

    if fp:
        return fp, "floorplan", fp, beds, baths, None
    if beds is not None and baths is not None:
        label = f"{beds}BR/{baths:.1f}BA"
        return label, "beds_baths", None, beds, baths, None
    bucket = _sqft_bucket(sqft)
    return f"{bucket} sqft", "sqft_bucket", None, beds, baths, bucket


# ── Main derivation function ───────────────────────────────────────────────────

def derive_unit_mix(output: CanonicalOutput) -> UnitMix:
    """Derive unit mix from a CanonicalOutput."""
    # Build charge index: unit_id → list[ChargeLine]
    charges_by_unit: dict[str, list[ChargeLine]] = defaultdict(list)
    for c in output.charges:
        charges_by_unit[c.unit_id].append(c)

    # Build market_rent index from leases
    market_by_unit: dict[str, Optional[Decimal]] = {}
    for lr in output.leases:
        market_by_unit[lr.unit_id] = lr.market_rent.value

    # Group units
    GroupData = dict  # using plain dict for simplicity
    groups: dict[str, GroupData] = {}
    group_meta: dict[str, tuple] = {}  # key → (basis, fp, beds, baths, sqft_bucket)

    for unit in output.units:
        if not unit.unit_id.is_present:
            continue
        uid = str(unit.unit_id.value)
        label, basis, fp, beds, baths, sqft_bucket = _group_key(unit)

        if label not in groups:
            groups[label] = {
                "units": [],
                "rents": [],
                "sqfts": [],
                "market_rents": [],
                "charge_cats": defaultdict(list),
            }
            group_meta[label] = (basis, fp, beds, baths, sqft_bucket)

        g = groups[label]
        g["units"].append(unit)

        # Sqft
        sqft_v: Optional[int] = unit.sqft.value
        if sqft_v and sqft_v > 0:
            g["sqfts"].append(sqft_v)

        # Market rent from lease
        mr = market_by_unit.get(uid)
        if mr is not None and mr > 0:
            g["market_rents"].append(mr)

        # Base rent + other charges from charge lines
        unit_charges = charges_by_unit.get(uid, [])
        base_rent: Optional[Decimal] = None
        for c in unit_charges:
            amt = c.amount
            if amt is None:
                continue
            if c.category == ChargeCategory.BASE_RENT and amt > 0:
                base_rent = (base_rent or Decimal("0")) + amt
            g["charge_cats"][c.category.value].append(amt)

        if unit.status == UnitStatus.OCCUPIED and base_rent is not None:
            g["rents"].append(base_rent)

    # Build UnitMixRow objects
    rows: list[UnitMixRow] = []
    for label, g in groups.items():
        basis, fp, beds, baths, sqft_bucket = group_meta[label]
        units_list: list[UnitRecord] = g["units"]
        unit_count  = len(units_list)
        occupied    = sum(1 for u in units_list if u.status == UnitStatus.OCCUPIED)
        vacant      = unit_count - occupied
        occ_rate    = occupied / unit_count if unit_count else 0.0

        avg_sqft    = sum(g["sqfts"]) / len(g["sqfts"]) if g["sqfts"] else None
        rents       = g["rents"]
        avg_rent    = sum(rents) / len(rents) if rents else None
        min_rent    = min(rents) if rents else None
        max_rent    = max(rents) if rents else None

        mkt_rents   = g["market_rents"]
        avg_market  = sum(mkt_rents) / len(mkt_rents) if mkt_rents else None

        rent_per_sqft: Optional[Decimal] = None
        if avg_rent and avg_sqft and avg_sqft > 0:
            rent_per_sqft = avg_rent / Decimal(str(avg_sqft))

        # Per-category averages
        charge_breakdown: dict[str, Optional[Decimal]] = {}
        for cat_name, amounts in g["charge_cats"].items():
            pos = [a for a in amounts if a is not None]
            charge_breakdown[cat_name] = sum(pos) / len(pos) if pos else None

        rows.append(UnitMixRow(
            group_key=label,
            grouping_basis=basis,
            floorplan=fp,
            beds=beds,
            baths=baths,
            sqft_bucket=sqft_bucket,
            unit_count=unit_count,
            occupied_count=occupied,
            vacant_count=vacant,
            occupancy_rate=occ_rate,
            avg_sqft=avg_sqft,
            avg_rent=avg_rent,
            min_rent=min_rent,
            max_rent=max_rent,
            rent_per_sqft=rent_per_sqft,
            avg_market_rent=avg_market,
            charge_breakdown=charge_breakdown,
        ))

    # Sort rows: floorplan first, then beds_baths, then sqft_bucket
    _order = {"floorplan": 0, "beds_baths": 1, "sqft_bucket": 2}
    rows.sort(key=lambda r: (
        _order.get(r.grouping_basis, 9),
        r.beds or 99,
        r.baths or 99.0,
        r.group_key,
    ))

    total_units    = sum(r.unit_count for r in rows)
    total_occupied = sum(r.occupied_count for r in rows)
    overall_occ    = total_occupied / total_units if total_units else 0.0

    all_rents = [r.avg_rent for r in rows if r.avg_rent is not None and r.occupied_count > 0]
    overall_rent: Optional[Decimal] = sum(all_rents) / len(all_rents) if all_rents else None

    return UnitMix(
        rows=rows,
        total_units=total_units,
        total_occupied=total_occupied,
        overall_occupancy=overall_occ,
        overall_avg_rent=overall_rent,
    )
