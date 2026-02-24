"""Deterministic validation rules for canonical rent roll records.

Each rule is a function that takes the CanonicalOutput and returns a list
of Exception dicts (empty list = no problem found).

Exception dict schema:
    {
        "rule":         str,           # rule name
        "severity":     "error" | "warning",
        "unit_id":      str | null,
        "raw_row":      int | null,    # 0-based
        "message":      str,
        "field":        str | null,    # affected field
        "value":        Any,           # offending value
        "suggestion":   str | null,    # optional repair hint
    }
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Optional

from ..mapping.schema import CanonicalOutput, ChargeLine, LeaseRecord, UnitRecord
from ..utils.types import (
    MONEY_SUSPICIOUS_HIGH, MONEY_SUSPICIOUS_LOW,
    ChargeCategory, LeaseStatus, UnitStatus,
)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _exc(
    rule: str,
    severity: str,
    message: str,
    *,
    unit_id: Optional[str] = None,
    raw_row: Optional[int] = None,
    field: Optional[str] = None,
    value: Any = None,
    suggestion: Optional[str] = None,
) -> dict:
    return {
        "rule":       rule,
        "severity":   severity,
        "unit_id":    unit_id,
        "raw_row":    raw_row,
        "message":    message,
        "field":      field,
        "value":      str(value) if value is not None else None,
        "suggestion": suggestion,
    }


# ── Individual rules ───────────────────────────────────────────────────────────

def rule_unit_id_required(output: CanonicalOutput) -> list[dict]:
    """unit_id must be non-null for each UnitRecord."""
    exc: list[dict] = []
    for u in output.units:
        if not u.unit_id.is_present:
            exc.append(_exc(
                "unit_id_required", "error",
                "unit_id is missing — row cannot be mapped to a unit",
                raw_row=u.raw_row_index,
                field="unit_id",
                suggestion="Ensure the Unit column is correctly mapped",
            ))
    return exc


def rule_duplicate_unit_ids(output: CanonicalOutput) -> list[dict]:
    """Flag duplicate unit_id values and prefer 'current' lease rows."""
    from collections import Counter
    exc: list[dict] = []
    ids = [str(u.unit_id.value) for u in output.units if u.unit_id.is_present]
    for uid, count in Counter(ids).items():
        if count > 1:
            exc.append(_exc(
                "duplicate_unit_id", "warning",
                f"unit_id '{uid}' appears {count} times",
                unit_id=uid,
                field="unit_id",
                value=uid,
                suggestion="Keep the row with lease_status=current; flag others",
            ))
    return exc


def rule_lease_date_order(output: CanonicalOutput) -> list[dict]:
    """lease_start must be <= lease_end when both are present."""
    exc: list[dict] = []
    for lr in output.leases:
        start: Optional[date] = lr.lease_start.value
        end: Optional[date]   = lr.lease_end.value
        if start is not None and end is not None and start > end:
            exc.append(_exc(
                "lease_date_order", "error",
                f"lease_start {start} > lease_end {end}",
                unit_id=lr.unit_id,
                raw_row=lr.raw_row_index,
                field="lease_start/lease_end",
                value=f"{start} / {end}",
                suggestion="Swap lease_start and lease_end if they are transposed",
            ))
    return exc


def rule_occupied_has_tenant(output: CanonicalOutput) -> list[dict]:
    """Occupied units should usually have a tenant name."""
    exc: list[dict] = []
    lease_by_uid: dict[str, LeaseRecord] = {lr.unit_id: lr for lr in output.leases}
    for u in output.units:
        if u.status != UnitStatus.OCCUPIED:
            continue
        uid = u.id
        if uid is None:
            continue
        lr = lease_by_uid.get(uid)
        if lr is None or not lr.tenant_name.is_present:
            exc.append(_exc(
                "occupied_missing_tenant", "warning",
                "Occupied unit has no tenant name",
                unit_id=uid,
                raw_row=u.raw_row_index,
                field="tenant_name",
                suggestion="Check if tenant name column is correctly mapped",
            ))
    return exc


def rule_vacant_no_tenant(output: CanonicalOutput) -> list[dict]:
    """Vacant units should not have a tenant name."""
    exc: list[dict] = []
    lease_by_uid: dict[str, LeaseRecord] = {lr.unit_id: lr for lr in output.leases}
    for u in output.units:
        if u.status != UnitStatus.VACANT:
            continue
        uid = u.id
        if uid is None:
            continue
        lr = lease_by_uid.get(uid)
        if lr and lr.tenant_name.is_present:
            exc.append(_exc(
                "vacant_has_tenant", "warning",
                f"Vacant unit has tenant name '{lr.tenant_name.value}'",
                unit_id=uid,
                raw_row=u.raw_row_index,
                field="tenant_name",
                value=lr.tenant_name.value,
                suggestion="Verify unit status — may be notice-to-vacate",
            ))
    return exc


def rule_suspicious_money(output: CanonicalOutput) -> list[dict]:
    """Flag charge amounts outside plausible monthly rent bounds."""
    exc: list[dict] = []
    for c in output.charges:
        amt: Optional[Decimal] = c.amount
        if amt is None:
            continue
        famt = float(amt)
        if famt > MONEY_SUSPICIOUS_HIGH:
            exc.append(_exc(
                "suspicious_money_high", "warning",
                f"Charge amount ${famt:,.2f} is unusually high for a monthly charge",
                unit_id=c.unit_id,
                raw_row=c.raw_row_index,
                field=c.source_header,
                value=famt,
                suggestion="Verify this is a monthly amount, not annual or one-time",
            ))
        if famt < MONEY_SUSPICIOUS_LOW:
            exc.append(_exc(
                "suspicious_money_low", "warning",
                f"Charge amount ${famt:,.2f} is a large negative — verify concession",
                unit_id=c.unit_id,
                raw_row=c.raw_row_index,
                field=c.source_header,
                value=famt,
                suggestion="Verify this concession amount is correct",
            ))
    return exc


def rule_base_rent_present(output: CanonicalOutput) -> list[dict]:
    """Every occupied unit should have at least one base_rent charge."""
    exc: list[dict] = []
    unit_status: dict[str, UnitStatus] = {
        str(u.unit_id.value): u.status
        for u in output.units if u.unit_id.is_present
    }
    units_with_base: set[str] = {
        c.unit_id for c in output.charges
        if c.category == ChargeCategory.BASE_RENT
        and c.amount is not None and c.amount > 0
    }
    for uid, status in unit_status.items():
        if status == UnitStatus.OCCUPIED and uid not in units_with_base:
            exc.append(_exc(
                "occupied_no_base_rent", "warning",
                "Occupied unit has no base_rent charge",
                unit_id=uid,
                field="base_rent",
                suggestion="Check if rent column is mapped; may be in a separate charge sub-row",
            ))
    return exc


def rule_low_confidence_fields(output: CanonicalOutput) -> list[dict]:
    """Flag any mapped field with confidence below the warning threshold."""
    THRESHOLD = 0.4
    exc: list[dict] = []
    for u in output.units:
        for fname in ("unit_id", "floorplan", "unit_status"):
            mf = getattr(u, fname)
            if mf.is_present and mf.confidence < THRESHOLD:
                exc.append(_exc(
                    "low_confidence_field", "warning",
                    f"Field '{fname}' mapped with low confidence {mf.confidence:.2f}",
                    unit_id=u.id,
                    raw_row=u.raw_row_index,
                    field=fname,
                    value=mf.value,
                    suggestion=f"Review header '{mf.source_header}' → '{fname}' mapping",
                ))
    return exc


# ── Runner ─────────────────────────────────────────────────────────────────────

ALL_RULES = [
    rule_unit_id_required,
    rule_duplicate_unit_ids,
    rule_lease_date_order,
    rule_occupied_has_tenant,
    rule_vacant_no_tenant,
    rule_suspicious_money,
    rule_base_rent_present,
    rule_low_confidence_fields,
]


def run_all_rules(output: CanonicalOutput) -> list[dict]:
    """Run all validation rules and return combined exception list."""
    all_exc: list[dict] = []
    for rule_fn in ALL_RULES:
        all_exc.extend(rule_fn(output))
    return all_exc
