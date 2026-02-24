"""Reconcile parsed charge totals against footer totals found in the source file.

If the source file has a "Total" row at the bottom (captured in footer_blocks),
sum the base_rent charges and compare with the footer value.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from ..extraction.raw_table import RawTable
from ..mapping.schema import CanonicalOutput, ChargeLine
from ..utils.money import parse_money
from ..utils.types import ChargeCategory


def _extract_footer_rent_total(footer_blocks: list[list[str]]) -> Optional[Decimal]:
    """Scan footer rows for a grand-total money value.

    Strategy: look for the largest numeric value in footer rows, assuming
    that's the total rent (most rent rolls put it in a prominent position).
    We also look for cells adjacent to keywords like "total rent", "grand total".
    """
    best: Optional[Decimal] = None

    for row in footer_blocks:
        for i, cell in enumerate(row):
            cell_lower = (cell or "").lower().strip()
            # Is this a label cell for a total?
            is_label = any(
                kw in cell_lower for kw in ("total", "grand", "rent total", "sum")
            )
            if is_label:
                # Look at next few cells for the amount
                for j in range(i + 1, min(i + 4, len(row))):
                    amt = parse_money(row[j])
                    if amt is not None and amt > 0:
                        if best is None or amt > best:
                            best = amt
                        break

    # Fallback: take the largest positive money value from any footer row
    if best is None:
        for row in footer_blocks:
            for cell in row:
                amt = parse_money(cell)
                if amt is not None and amt > 100:   # ignore trivially small numbers
                    if best is None or amt > best:
                        best = amt

    return best


def reconcile_totals(
    output: CanonicalOutput,
    raw_table: RawTable,
    tolerance: float = 0.01,
) -> list[dict]:
    """Compare sum of base_rent charges against footer totals.

    Returns a list of exception dicts (empty = OK).
    tolerance: relative tolerance (0.01 = 1%).
    """
    if not raw_table.footer_blocks:
        return []

    footer_total = _extract_footer_rent_total(raw_table.footer_blocks)
    if footer_total is None:
        return []

    parsed_total = sum(
        c.amount for c in output.charges
        if c.category == ChargeCategory.BASE_RENT
        and c.amount is not None
        and c.amount > 0
    )

    if parsed_total == 0:
        return [{
            "rule": "total_reconciliation",
            "severity": "warning",
            "unit_id": None,
            "raw_row": None,
            "message": (
                f"Footer total ${footer_total:,.2f} found but no base_rent charges parsed; "
                "cannot reconcile"
            ),
            "field": "base_rent",
            "value": str(footer_total),
            "suggestion": "Check that the rent column is correctly identified as base_rent",
        }]

    diff = abs(footer_total - parsed_total)
    rel_diff = float(diff / footer_total) if footer_total else 0.0

    if rel_diff > tolerance:
        return [{
            "rule": "total_reconciliation",
            "severity": "warning",
            "unit_id": None,
            "raw_row": None,
            "message": (
                f"Parsed base_rent total ${parsed_total:,.2f} differs from "
                f"footer total ${footer_total:,.2f} by {rel_diff * 100:.1f}% "
                f"(tolerance {tolerance * 100:.0f}%)"
            ),
            "field": "base_rent",
            "value": f"parsed={parsed_total}, footer={footer_total}",
            "suggestion": (
                "Check for missing units, excluded rows, or concessions counted in rent"
            ),
        }]

    return []
