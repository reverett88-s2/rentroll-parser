"""Canonical data models for the rent roll parser output.

All monetary amounts use Decimal.
All dates use datetime.date.
Each field carries a MappedField wrapper that stores provenance.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from ..utils.types import ChargeCategory, LeaseStatus, UnitStatus


# ═══════════════════════════════════════════════════════════════════════════════
# Provenance wrapper
# ═══════════════════════════════════════════════════════════════════════════════

class MappedField(BaseModel):
    """Stores a parsed value together with its mapping provenance."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    value:        Any                   = None   # the parsed, typed value
    source_header: Optional[str]        = None   # original column header used
    source_cell:  Optional[str]         = None   # raw cell string
    confidence:   float                 = 1.0    # 0–1
    notes:        str                   = ""

    @property
    def is_present(self) -> bool:
        return self.value is not None

    def __repr__(self) -> str:
        return f"MappedField({self.value!r}, conf={self.confidence:.2f})"


def _field(
    value: Any = None,
    *,
    header: Optional[str] = None,
    cell: Optional[str] = None,
    confidence: float = 1.0,
    notes: str = "",
) -> MappedField:
    """Shorthand to build a MappedField."""
    return MappedField(
        value=value,
        source_header=header,
        source_cell=cell,
        confidence=confidence,
        notes=notes,
    )


# ═══════════════════════════════════════════════════════════════════════════════
# Canonical records
# ═══════════════════════════════════════════════════════════════════════════════

class UnitRecord(BaseModel):
    """One physical unit in the property."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    unit_id:   MappedField = Field(default_factory=MappedField)   # required
    building:  MappedField = Field(default_factory=MappedField)   # optional
    floorplan: MappedField = Field(default_factory=MappedField)   # optional
    beds:      MappedField = Field(default_factory=MappedField)   # optional int
    baths:     MappedField = Field(default_factory=MappedField)   # optional float
    sqft:      MappedField = Field(default_factory=MappedField)   # optional int
    unit_status: MappedField = Field(default_factory=MappedField) # UnitStatus

    # Raw row index for error reporting
    raw_row_index: Optional[int] = None

    @property
    def id(self) -> Optional[str]:
        return self.unit_id.value

    @property
    def status(self) -> UnitStatus:
        v = self.unit_status.value
        if isinstance(v, UnitStatus):
            return v
        return UnitStatus.UNKNOWN


class LeaseRecord(BaseModel):
    """Lease / tenant information for a unit."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    unit_id:      str                              # FK → UnitRecord.id
    tenant_name:  MappedField = Field(default_factory=MappedField)
    lease_start:  MappedField = Field(default_factory=MappedField)
    lease_end:    MappedField = Field(default_factory=MappedField)
    move_in:      MappedField = Field(default_factory=MappedField)
    move_out:     MappedField = Field(default_factory=MappedField)
    lease_status: MappedField = Field(default_factory=MappedField)  # LeaseStatus
    market_rent:  MappedField = Field(default_factory=MappedField)  # Decimal, optional

    raw_row_index: Optional[int] = None

    @property
    def status(self) -> LeaseStatus:
        v = self.lease_status.value
        if isinstance(v, LeaseStatus):
            return v
        return LeaseStatus.UNKNOWN


class ChargeLine(BaseModel):
    """One charge line for a unit (rent, fee, concession, etc.)."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    unit_id:        str
    category:       ChargeCategory
    description:    Optional[str]      = None
    amount_monthly: MappedField = Field(default_factory=MappedField)  # Decimal

    raw_row_index: Optional[int] = None
    source_header: Optional[str] = None   # which column produced this charge

    @property
    def amount(self) -> Optional[Decimal]:
        return self.amount_monthly.value


class ParsingMetadata(BaseModel):
    """Metadata about the parsing run."""
    source_file:        str
    sheet_name:         Optional[str]  = None
    total_raw_rows:     int            = 0
    data_rows_parsed:   int            = 0
    units_found:        int            = 0
    charges_found:      int            = 0
    exceptions_count:   int            = 0
    llm_repairs:        int            = 0
    warnings:           list[str]      = Field(default_factory=list)
    parsing_confidence: float          = 1.0


class CanonicalOutput(BaseModel):
    """Full output of the parse pipeline."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    units:    list[UnitRecord]    = Field(default_factory=list)
    leases:   list[LeaseRecord]   = Field(default_factory=list)
    charges:  list[ChargeLine]    = Field(default_factory=list)
    metadata: ParsingMetadata     = Field(default_factory=lambda: ParsingMetadata(source_file=""))

    def to_dict(self) -> dict:
        """Serialise to a plain dict (JSON-friendly, Decimal→str, date→str)."""
        import json
        from decimal import Decimal
        from datetime import date

        def _default(o: object) -> object:
            if isinstance(o, Decimal):
                return str(o)
            if isinstance(o, date):
                return o.isoformat()
            if isinstance(o, MappedField):
                return _mf(o)
            raise TypeError(f"Not serialisable: {type(o)}")

        def _mf(mf: MappedField) -> dict:
            return {
                "value": _scalar(mf.value),
                "source_header": mf.source_header,
                "source_cell": mf.source_cell,
                "confidence": mf.confidence,
                "notes": mf.notes,
            }

        def _scalar(v: object) -> object:
            if v is None:
                return None
            if isinstance(v, Decimal):
                return str(v)
            if isinstance(v, date):
                return v.isoformat()
            if hasattr(v, "value"):   # Enum
                return v.value
            return v

        def _unit(u: UnitRecord) -> dict:
            return {
                "unit_id": _mf(u.unit_id),
                "building": _mf(u.building),
                "floorplan": _mf(u.floorplan),
                "beds": _mf(u.beds),
                "baths": _mf(u.baths),
                "sqft": _mf(u.sqft),
                "unit_status": _mf(u.unit_status),
                "raw_row_index": u.raw_row_index,
            }

        def _lease(lr: LeaseRecord) -> dict:
            return {
                "unit_id": lr.unit_id,
                "tenant_name": _mf(lr.tenant_name),
                "lease_start": _mf(lr.lease_start),
                "lease_end": _mf(lr.lease_end),
                "move_in": _mf(lr.move_in),
                "move_out": _mf(lr.move_out),
                "lease_status": _mf(lr.lease_status),
                "market_rent": _mf(lr.market_rent),
                "raw_row_index": lr.raw_row_index,
            }

        def _charge(c: ChargeLine) -> dict:
            return {
                "unit_id": c.unit_id,
                "category": c.category.value,
                "description": c.description,
                "amount_monthly": _mf(c.amount_monthly),
                "raw_row_index": c.raw_row_index,
                "source_header": c.source_header,
            }

        return {
            "units": [_unit(u) for u in self.units],
            "leases": [_lease(lr) for lr in self.leases],
            "charges": [_charge(c) for c in self.charges],
            "metadata": self.metadata.model_dump(),
        }
