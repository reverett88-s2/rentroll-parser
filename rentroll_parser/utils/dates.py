"""Date parsing utilities.

Handles a wide variety of formats found in rent rolls:
    "01/15/2024"    MM/DD/YYYY
    "1/5/24"        M/D/YY
    "2024-01-15"    ISO 8601
    "15-Jan-2024"   D-Mon-YYYY
    "Jan 15, 2024"  Mon DD, YYYY
    "January 2024"  Month YYYY  (→ first of month)
    Excel serials   (int/float) via xlrd date conversion note

Returns datetime.date.  Never raises — returns None on failure.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional

_FORMATS = [
    "%m/%d/%Y",
    "%m/%d/%y",
    "%Y-%m-%d",
    "%m-%d-%Y",
    "%m-%d-%y",
    "%d-%b-%Y",
    "%d-%b-%y",
    "%b %d, %Y",
    "%b %d %Y",
    "%B %d, %Y",
    "%B %d %Y",
    "%Y/%m/%d",
    "%d/%m/%Y",     # less common but seen in some imports
    "%b-%Y",        # "Jan-2024" → first of month
    "%B %Y",        # "January 2024" → first of month
    "%m/%Y",        # "01/2024" → first of month
]

# Blank / N/A tokens
_NONE_TOKENS = frozenset({
    "", "-", "--", "n/a", "na", "none", "null", "tbd", ".", "..", "...",
})

# Regex for Excel serial numbers (integers between 20000 and 60000)
_EXCEL_SERIAL_RE = re.compile(r"^\d{5}$")


def _from_excel_serial(serial: int | float) -> Optional[date]:
    """Convert an Excel date serial (days since 1899-12-30) to a date."""
    try:
        # Excel's epoch is Dec 30, 1899; serial 1 = Jan 1, 1900
        from datetime import timedelta
        base = date(1899, 12, 30)
        return base + timedelta(days=int(serial))
    except Exception:
        return None


def parse_date(value: object) -> Optional[date]:
    """Parse a cell value to datetime.date, or return None."""
    if value is None:
        return None

    # Already a date/datetime
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value

    # Numeric → possible Excel serial
    if isinstance(value, (int, float)):
        if 10_000 < value < 60_000:
            return _from_excel_serial(value)
        return None

    raw = str(value).strip()
    if raw.lower() in _NONE_TOKENS:
        return None

    # Excel serial as string
    if _EXCEL_SERIAL_RE.match(raw):
        serial = int(raw)
        if 10_000 < serial < 60_000:
            return _from_excel_serial(serial)

    for fmt in _FORMATS:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue

    return None


def parse_year_month(value: object) -> Optional[date]:
    """Parse a year-only or year-month value to the first of that month/year."""
    raw = str(value).strip() if value else ""
    for fmt in ("%Y", "%m/%Y", "%b %Y", "%B %Y", "%b-%Y"):
        try:
            return datetime.strptime(raw, fmt).date().replace(day=1)
        except ValueError:
            continue
    return parse_date(value)
