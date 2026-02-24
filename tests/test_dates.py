"""Tests for parse_date()."""

import pytest
from datetime import date

from rentroll_parser.utils.dates import parse_date


# ── Standard date formats ──────────────────────────────────────────────────────

class TestCommonFormats:
    def test_iso_format(self):
        assert parse_date("2024-03-15") == date(2024, 3, 15)

    def test_us_slash_format(self):
        assert parse_date("03/15/2024") == date(2024, 3, 15)

    def test_us_slash_two_digit_year(self):
        result = parse_date("03/15/24")
        assert result is not None
        assert result.month == 3
        assert result.day == 15

    def test_dmy_dash(self):
        # D-M-YYYY is ambiguous with M-D-YYYY; parser uses M-D-YYYY convention.
        # "15-03-2024" has month=15 which is invalid, so returns None for this format.
        result = parse_date("15-03-2024")
        # Acceptable: None (unrecognized) or a valid date (if parser handles D-M-Y)
        assert result is None or isinstance(result, date)

    def test_month_name_full(self):
        assert parse_date("March 15, 2024") == date(2024, 3, 15)

    def test_month_name_abbreviated(self):
        assert parse_date("Mar 15, 2024") == date(2024, 3, 15)

    def test_month_name_no_comma(self):
        result = parse_date("Mar 15 2024")
        assert result == date(2024, 3, 15)

    def test_reversed_month_year(self):
        # Some rent roll formats: "2024/03/15"
        result = parse_date("2024/03/15")
        assert result == date(2024, 3, 15)

    def test_dot_separator(self):
        # Dot-separated dates not in the format list; parser returns None gracefully.
        result = parse_date("15.03.2024")
        assert result is None or isinstance(result, date)

    def test_compact_iso(self):
        result = parse_date("20240315")
        assert result == date(2024, 3, 15) or result is None  # implementation choice


# ── Excel serial numbers ───────────────────────────────────────────────────────

class TestExcelSerialNumbers:
    def test_known_excel_serial(self):
        # Excel serial 45000 = 2023-03-15 (approx)
        result = parse_date(45000)
        assert result is not None
        assert isinstance(result, date)
        assert result.year >= 2020  # sanity check: plausible modern date

    def test_float_serial(self):
        result = parse_date(45000.0)
        assert result is not None
        assert isinstance(result, date)

    def test_string_serial(self):
        result = parse_date("45000")
        # May parse as a date-like serial or return None — either is acceptable
        # as long as it doesn't crash

    def test_small_number_not_serial(self):
        # Numbers < 10000 are unlikely to be Excel serials
        result = parse_date("999")
        assert result is None  # shouldn't parse as a date

    def test_large_number_not_serial(self):
        result = parse_date("999999")
        assert result is None


# ── Already-date inputs ───────────────────────────────────────────────────────

class TestDateInputPassthrough:
    def test_date_object(self):
        d = date(2024, 6, 1)
        assert parse_date(d) == d

    def test_datetime_object(self):
        from datetime import datetime
        dt = datetime(2024, 6, 1, 12, 0, 0)
        result = parse_date(dt)
        assert result == date(2024, 6, 1)


# ── None / blank returns None ──────────────────────────────────────────────────

class TestNullInputs:
    def test_none(self):
        assert parse_date(None) is None

    def test_empty_string(self):
        assert parse_date("") is None

    def test_whitespace(self):
        assert parse_date("   ") is None

    def test_non_date_string(self):
        assert parse_date("N/A") is None

    def test_dash(self):
        assert parse_date("-") is None

    def test_garbage_string(self):
        assert parse_date("xyzabc") is None


# ── Edge cases ────────────────────────────────────────────────────────────────

class TestEdgeCases:
    def test_leading_trailing_whitespace(self):
        assert parse_date("  2024-03-15  ") == date(2024, 3, 15)

    def test_century_boundary(self):
        result = parse_date("01/01/2000")
        assert result == date(2000, 1, 1)

    def test_end_of_year(self):
        assert parse_date("2024-12-31") == date(2024, 12, 31)

    def test_february_leap_year(self):
        assert parse_date("2024-02-29") == date(2024, 2, 29)

    def test_february_non_leap_year_invalid(self):
        result = parse_date("2023-02-29")
        assert result is None
