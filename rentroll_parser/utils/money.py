"""Money / currency parsing utilities.

All monetary values are stored as Decimal to avoid floating-point errors.

Handles:
    "$1,234.56"    → Decimal("1234.56")
    "(1,234.56)"   → Decimal("-1234.56")    # accounting negatives
    "-$1,234"      → Decimal("-1234")
    "1234"         → Decimal("1234")
    ""             → None
    "N/A"          → None
    "free"         → Decimal("0")
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Optional


# Values that map to zero (free amenity, waived charge, etc.)
_ZERO_TOKENS = frozenset({"free", "waived", "included", "n/c", "nc", "0"})

# Values that map to None
_NONE_TOKENS = frozenset({
    "", "-", "--", "---", "n/a", "na", "none", "null",
    "tbd", "?", ".", "..", "...",
})

# Strip these characters before parsing
_STRIP_RE = re.compile(r"[\s$,]")


def parse_money(value: object) -> Optional[Decimal]:
    """Parse a cell value to Decimal, or return None if unparseable.

    Never raises — returns None on failure and logs nothing (caller decides).
    """
    if value is None:
        return None

    raw = str(value).strip().lower()

    if raw in _NONE_TOKENS:
        return None
    if raw in _ZERO_TOKENS:
        return Decimal("0")

    # Detect accounting negatives: (1,234.56) or ($1,234.56)
    negative = False
    if raw.startswith("(") and raw.endswith(")"):
        raw = raw[1:-1].strip()
        negative = True

    # Strip $ and commas and whitespace
    cleaned = _STRIP_RE.sub("", raw)

    # Handle leading minus
    if cleaned.startswith("-"):
        negative = True
        cleaned = cleaned[1:]

    try:
        result = Decimal(cleaned)
    except InvalidOperation:
        return None

    return -result if negative else result


def format_money(value: Optional[Decimal], *, symbol: bool = True) -> str:
    """Format a Decimal as a display string. Returns '' for None."""
    if value is None:
        return ""
    prefix = "$" if symbol else ""
    if value < 0:
        return f"-{prefix}{abs(value):,.2f}"
    return f"{prefix}{value:,.2f}"
