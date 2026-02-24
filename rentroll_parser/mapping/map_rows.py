"""Row-level mapping: convert a RawTable into canonical UnitRecord / LeaseRecord / ChargeLine.

Handles both:
  - Single-row-per-unit formats (one row = one unit with charge columns)
  - Multi-row-per-unit formats (unit header row + charge sub-rows)

Multi-row detection: if the unit_id column has >30% blank cells in data rows,
the file is treated as multi-row and rows are grouped by unit.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Optional

from ..extraction.raw_table import RawTable
from ..utils.logging import ParseLog
from ..utils.money import parse_money
from ..utils.types import ChargeCategory, Confidence, UnitStatus
from .normalize import (
    category_for_target,
    is_vacant_name,
    parse_beds,
    parse_baths,
    parse_lease_status,
    parse_sqft,
    parse_unit_status,
)
from .schema import (
    CanonicalOutput,
    ChargeLine,
    LeaseRecord,
    MappedField,
    ParsingMetadata,
    UnitRecord,
    _field,
)
from .synonyms import SYNONYMS, build_field_map

# Charge target fields (produce ChargeLine records)
_CHARGE_TARGETS = frozenset({
    "base_rent", "concession", "pet_rent", "parking", "storage",
    "amenity", "utility", "mtm_premium", "other_income", "deposit",
    "delinquency",
})

# Fields that apply to UnitRecord
_UNIT_TARGETS = frozenset({"unit_id", "building", "floorplan", "beds", "baths", "sqft", "unit_status"})

# Fields that apply to LeaseRecord
_LEASE_TARGETS = frozenset({
    "tenant_name", "lease_start", "lease_end", "move_in", "move_out",
    "lease_status", "market_rent",
})


def _mf(value: object, header: str, cell: str, confidence: float, notes: str = "") -> MappedField:
    return MappedField(
        value=value, source_header=header,
        source_cell=cell, confidence=confidence, notes=notes,
    )


def _is_multirow(raw_table: RawTable, unit_id_header: Optional[str]) -> bool:
    """Return True if this looks like a multi-row-per-unit format."""
    if unit_id_header is None:
        return False
    if unit_id_header not in raw_table.headers:
        return False
    col_idx = raw_table.headers.index(unit_id_header)
    vals = raw_table.col_values(col_idx)
    if not vals:
        return False
    blank_ratio = sum(1 for v in vals if not v.strip()) / len(vals)
    return blank_ratio > 0.30


def _parse_unit_row(
    row: dict[str, str],
    field_map: dict[str, tuple[str, float]],
    row_idx: int,
    log: ParseLog,
) -> UnitRecord:
    """Map a single dict row to a UnitRecord."""
    def _get(target: str) -> tuple[str, str, float]:
        """Return (header, cell_value, confidence) for a target field."""
        match = field_map.get(target)
        if match is None:
            return "", "", 0.0
        header, score = match
        cell = row.get(header, "")
        return header, cell, score

    # unit_id
    uid_h, uid_v, uid_c = _get("unit_id")
    unit_id = uid_v.strip() or None

    # building
    b_h, b_v, b_c = _get("building")
    building = b_v.strip() or None

    # floorplan
    fp_h, fp_v, fp_c = _get("floorplan")
    floorplan = fp_v.strip() or None

    # beds / baths
    beds_h, beds_v, beds_c = _get("beds")
    baths_h, baths_v, baths_c = _get("baths")
    beds = parse_beds(beds_v)
    baths = parse_baths(baths_v)

    # If beds/baths not mapped separately, try to parse from floorplan string
    if beds is None and floorplan:
        beds = parse_beds(floorplan)
    if baths is None and floorplan:
        baths = parse_baths(floorplan)

    # sqft
    sqft_h, sqft_v, sqft_c = _get("sqft")
    sqft = parse_sqft(sqft_v)

    # unit_status — check tenant_name as a fallback signal
    us_h, us_v, us_c = _get("unit_status")
    unit_status = parse_unit_status(us_v)

    if unit_status == UnitStatus.UNKNOWN:
        tn_h, tn_v, tn_c = _get("tenant_name")
        if tn_v.strip() and not is_vacant_name(tn_v):
            unit_status = UnitStatus.OCCUPIED
            us_c = f"inferred from tenant_name={tn_v!r}"
            us_h = tn_h

    return UnitRecord(
        unit_id=_mf(unit_id, uid_h, uid_v, uid_c),
        building=_mf(building, b_h, b_v, b_c),
        floorplan=_mf(floorplan, fp_h, fp_v, fp_c),
        beds=_mf(beds, beds_h, beds_v, beds_c),
        baths=_mf(baths, baths_h, baths_v, baths_c),
        sqft=_mf(sqft, sqft_h, sqft_v, sqft_c),
        unit_status=_mf(unit_status, us_h, us_v, us_c),
        raw_row_index=row_idx,
    )


def _parse_lease_row(
    row: dict[str, str],
    unit_id: str,
    field_map: dict[str, tuple[str, float]],
    row_idx: int,
) -> LeaseRecord:
    """Map a single dict row to a LeaseRecord."""
    from ..utils.dates import parse_date

    def _get(target: str) -> tuple[str, str, float]:
        match = field_map.get(target)
        if match is None:
            return "", "", 0.0
        header, score = match
        return header, row.get(header, ""), score

    tn_h, tn_v, tn_c = _get("tenant_name")
    ls_h, ls_v, ls_c = _get("lease_start")
    le_h, le_v, le_c = _get("lease_end")
    mi_h, mi_v, mi_c = _get("move_in")
    mo_h, mo_v, mo_c = _get("move_out")
    lst_h, lst_v, lst_c = _get("lease_status")
    mr_h, mr_v, mr_c = _get("market_rent")

    return LeaseRecord(
        unit_id=unit_id,
        tenant_name=_mf(tn_v.strip() or None, tn_h, tn_v, tn_c),
        lease_start=_mf(parse_date(ls_v), ls_h, ls_v, ls_c),
        lease_end=_mf(parse_date(le_v), le_h, le_v, le_c),
        move_in=_mf(parse_date(mi_v), mi_h, mi_v, mi_c),
        move_out=_mf(parse_date(mo_v), mo_h, mo_v, mo_c),
        lease_status=_mf(parse_lease_status(lst_v), lst_h, lst_v, lst_c),
        market_rent=_mf(parse_money(mr_v), mr_h, mr_v, mr_c),
        raw_row_index=row_idx,
    )


def _parse_charge_columns(
    row: dict[str, str],
    unit_id: str,
    field_map: dict[str, tuple[str, float]],
    row_idx: int,
    log: ParseLog,
) -> list[ChargeLine]:
    """Extract all charge columns from a row."""
    charges: list[ChargeLine] = []

    for target in _CHARGE_TARGETS:
        match = field_map.get(target)
        if match is None:
            continue
        header, score = match
        cell_v = row.get(header, "")
        amt = parse_money(cell_v)
        if amt is None:
            continue
        category = category_for_target(target, header)
        charges.append(ChargeLine(
            unit_id=unit_id,
            category=category,
            description=header,
            amount_monthly=_mf(amt, header, cell_v, score),
            raw_row_index=row_idx,
            source_header=header,
        ))

    # Scan unmapped columns for charge-like values
    # (columns that look like charge codes with numeric values)
    mapped_headers = {v[0] for v in field_map.values()}
    _CHARGE_LIKE_RE = re.compile(
        r"\b(rent|fee|parking|pet|stor|ameni|utility|concession|trash|pest"
        r"|water|electric|gas|deposit|other|misc|premium)\b", re.I
    )
    for h in row:
        if h in mapped_headers or h.startswith("_col_"):
            continue
        cell_v = row.get(h, "")
        amt = parse_money(cell_v)
        if amt is not None and amt != Decimal("0"):
            if _CHARGE_LIKE_RE.search(h):
                charges.append(ChargeLine(
                    unit_id=unit_id,
                    category=ChargeCategory.UNKNOWN,
                    description=h,
                    amount_monthly=_mf(amt, h, cell_v, Confidence.LOW),
                    raw_row_index=row_idx,
                    source_header=h,
                ))
                log.info("Mapping", f"Captured unmapped charge column '{h}' = {amt}", row=row_idx)

    return charges


def map_rows(raw_table: RawTable, log: ParseLog) -> CanonicalOutput:
    """Convert a RawTable to CanonicalOutput.

    Handles both single-row and multi-row per unit formats.
    """
    headers = raw_table.headers
    field_map = build_field_map(headers)

    # Log mapping decisions
    log.info("Mapping", f"Mapped {len(field_map)} fields from {len(headers)} headers")
    for target, (header, score) in field_map.items():
        log.info("Mapping", f"  '{target}' → '{header}' (score={score:.2f})")

    unit_id_info = field_map.get("unit_id")
    unit_id_header: Optional[str] = unit_id_info[0] if unit_id_info else None

    if unit_id_header is None:
        log.warn("Mapping", "No unit_id column found — all rows will have null unit_id")

    is_multi = _is_multirow(raw_table, unit_id_header)
    if is_multi:
        log.info("Mapping", "Multi-row-per-unit format detected (unit_id column has gaps)")

    units: list[UnitRecord] = []
    leases: list[LeaseRecord] = []
    charges: list[ChargeLine] = []

    if is_multi:
        _map_multirow(raw_table, field_map, unit_id_header, units, leases, charges, log)
    else:
        _map_singlerow(raw_table, field_map, units, leases, charges, log)

    metadata = ParsingMetadata(
        source_file=raw_table.source_meta.file_path,
        sheet_name=raw_table.source_meta.sheet_name,
        total_raw_rows=raw_table.num_rows(),
        data_rows_parsed=raw_table.num_rows(),
        units_found=len(units),
        charges_found=len(charges),
        warnings=raw_table.warnings,
    )

    return CanonicalOutput(units=units, leases=leases, charges=charges, metadata=metadata)


def _map_singlerow(
    raw_table: RawTable,
    field_map: dict[str, tuple[str, float]],
    units: list[UnitRecord],
    leases: list[LeaseRecord],
    charges: list[ChargeLine],
    log: ParseLog,
) -> None:
    """Map single-row-per-unit format."""
    for row_idx, row in enumerate(raw_table.to_dicts()):
        unit = _parse_unit_row(row, field_map, row_idx, log)
        if not unit.unit_id.is_present:
            log.warn("Mapping", f"Row {row_idx + 1}: no unit_id — skipped", row=row_idx)
            continue

        uid = str(unit.unit_id.value)
        units.append(unit)
        leases.append(_parse_lease_row(row, uid, field_map, row_idx))
        charges.extend(_parse_charge_columns(row, uid, field_map, row_idx, log))


def _map_multirow(
    raw_table: RawTable,
    field_map: dict[str, tuple[str, float]],
    unit_id_header: Optional[str],
    units: list[UnitRecord],
    leases: list[LeaseRecord],
    charges: list[ChargeLine],
    log: ParseLog,
) -> None:
    """Map multi-row-per-unit format.

    Unit header rows (where unit_id column is non-blank) start a new unit.
    Sub-rows (unit_id blank) contribute additional charge lines.

    For sub-rows: if a field_map charge target column is non-blank, add a ChargeLine.
    Alternatively, detect Charge Code + Amount column pairs.
    """
    # Detect charge code column (e.g. "Charge Code", "Code", "Trans Code")
    _CC_RE = re.compile(r"charge\s*code|trans\s*code|\bcode\b", re.I)
    charge_code_header: Optional[str] = next(
        (h for h in raw_table.headers if _CC_RE.search(h)), None
    )
    # Amount column for sub-rows
    _AMT_RE = re.compile(r"\bamount\b|\bscheduled\b|\bactual\b", re.I)
    charge_amt_header: Optional[str] = next(
        (h for h in raw_table.headers if _AMT_RE.search(h)), None
    )
    if charge_code_header:
        log.info("Mapping", f"Multi-row: charge code column='{charge_code_header}', amount='{charge_amt_header}'")

    # Synonym map for charge codes seen in Charge Code column
    _CODE_SYNONYMS: dict[str, ChargeCategory] = {
        "rent":      ChargeCategory.BASE_RENT,
        "rnta":      ChargeCategory.BASE_RENT,
        "rnt":       ChargeCategory.BASE_RENT,
        "base rent": ChargeCategory.BASE_RENT,
        "conc":      ChargeCategory.CONCESSION,
        "pet":       ChargeCategory.PET_RENT,
        "park":      ChargeCategory.PARKING,
        "garage":    ChargeCategory.PARKING,
        "stor":      ChargeCategory.STORAGE,
        "amty":      ChargeCategory.AMENITY,
        "amenity":   ChargeCategory.AMENITY,
        "trash":     ChargeCategory.UTILITY,
        "pest":      ChargeCategory.UTILITY,
        "water":     ChargeCategory.UTILITY,
        "rubs":      ChargeCategory.RUBS,
    }

    def _guess_cat(code: str) -> ChargeCategory:
        lower = code.lower().strip()
        for kw, cat in _CODE_SYNONYMS.items():
            if kw in lower:
                return cat
        return ChargeCategory.UNKNOWN

    uid_col = unit_id_header
    current_uid: Optional[str] = None
    current_row_idx: Optional[int] = None

    for row_idx, row in enumerate(raw_table.to_dicts()):
        uid_val = row.get(uid_col, "").strip() if uid_col else ""

        if uid_val:
            # New unit header row
            unit = _parse_unit_row(row, field_map, row_idx, log)
            if not unit.unit_id.is_present:
                # Unit type row or total row — skip
                continue
            current_uid = str(unit.unit_id.value)
            current_row_idx = row_idx
            units.append(unit)
            leases.append(_parse_lease_row(row, current_uid, field_map, row_idx))
            # Unit row may also have charge columns
            charges.extend(_parse_charge_columns(row, current_uid, field_map, row_idx, log))

        elif current_uid is not None:
            # Sub-row belonging to current unit
            if charge_code_header and charge_amt_header:
                code = row.get(charge_code_header, "").strip()
                amt_v = row.get(charge_amt_header, "").strip()
                amt = parse_money(amt_v)
                if code and amt is not None:
                    cat = _guess_cat(code)
                    charges.append(ChargeLine(
                        unit_id=current_uid,
                        category=cat,
                        description=code,
                        amount_monthly=_mf(amt, charge_amt_header, amt_v, Confidence.HIGH),
                        raw_row_index=row_idx,
                        source_header=charge_code_header,
                    ))
            else:
                # Fall back to scanning charge columns in field_map
                charges.extend(_parse_charge_columns(row, current_uid, field_map, row_idx, log))
