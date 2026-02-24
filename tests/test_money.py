"""Tests for parse_money()."""

import pytest
from decimal import Decimal

from rentroll_parser.utils.money import parse_money


# ── Happy path ─────────────────────────────────────────────────────────────────

class TestParseMoneyHappyPath:
    def test_plain_integer(self):
        assert parse_money("1500") == Decimal("1500")

    def test_decimal_two_places(self):
        assert parse_money("1500.00") == Decimal("1500.00")

    def test_with_dollar_sign(self):
        assert parse_money("$1,500.00") == Decimal("1500.00")

    def test_with_commas(self):
        assert parse_money("2,450.75") == Decimal("2450.75")

    def test_dollar_and_commas(self):
        assert parse_money("$12,345.67") == Decimal("12345.67")

    def test_negative_with_minus(self):
        assert parse_money("-250.00") == Decimal("-250.00")

    def test_negative_with_dollar(self):
        assert parse_money("-$100.00") == Decimal("-100.00")

    def test_parenthetical_negative(self):
        assert parse_money("(500.00)") == Decimal("-500.00")

    def test_parenthetical_negative_with_dollar(self):
        assert parse_money("($75.50)") == Decimal("-75.50")

    def test_zero(self):
        assert parse_money("0") == Decimal("0")

    def test_zero_decimal(self):
        assert parse_money("0.00") == Decimal("0.00")

    def test_integer_string(self):
        assert parse_money("2000") == Decimal("2000")

    def test_float_string(self):
        assert parse_money("1850.5") == Decimal("1850.5")


# ── Zero-value tokens ──────────────────────────────────────────────────────────

class TestZeroTokens:
    def test_free(self):
        result = parse_money("free")
        assert result == Decimal("0") or result is None

    def test_waived(self):
        result = parse_money("waived")
        assert result == Decimal("0") or result is None

    def test_na_token(self):
        result = parse_money("n/a")
        assert result is None

    def test_dash(self):
        result = parse_money("-")
        assert result is None or result == Decimal("0")


# ── None / blank returns None ──────────────────────────────────────────────────

class TestNullInputs:
    def test_none_input(self):
        assert parse_money(None) is None

    def test_empty_string(self):
        assert parse_money("") is None

    def test_whitespace_only(self):
        assert parse_money("   ") is None

    def test_non_numeric_string(self):
        assert parse_money("abc") is None

    def test_letter_mix(self):
        assert parse_money("$abc.00") is None


# ── Already-numeric inputs ─────────────────────────────────────────────────────

class TestNumericInputs:
    def test_int_input(self):
        assert parse_money(1500) == Decimal("1500")

    def test_float_input(self):
        result = parse_money(1500.50)
        assert result is not None
        assert abs(result - Decimal("1500.50")) < Decimal("0.01")

    def test_decimal_input(self):
        assert parse_money(Decimal("950.00")) == Decimal("950.00")


# ── Edge cases ────────────────────────────────────────────────────────────────

class TestEdgeCases:
    def test_large_amount(self):
        assert parse_money("$50,000.00") == Decimal("50000.00")

    def test_small_cents(self):
        assert parse_money("0.99") == Decimal("0.99")

    def test_leading_trailing_whitespace(self):
        assert parse_money("  $1,200.00  ") == Decimal("1200.00")

    def test_negative_zero(self):
        result = parse_money("(0.00)")
        assert result is not None
        assert result == Decimal("0.00") or result == Decimal("-0.00")
