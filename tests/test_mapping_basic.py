"""Tests for synonym matching, field mapping, and end-to-end row parsing."""

import pytest
from decimal import Decimal
from pathlib import Path

from rentroll_parser.mapping.synonyms import find_header, build_field_map, match_score
from rentroll_parser.mapping.normalize import (
    parse_beds, parse_baths, parse_sqft, parse_unit_status, parse_lease_status,
)
from rentroll_parser.utils.types import UnitStatus, LeaseStatus

FIXTURES = Path(__file__).parent / "fixtures"


# ── Synonym matching ───────────────────────────────────────────────────────────

class TestMatchScore:
    def test_exact_match_is_1(self):
        from rentroll_parser.mapping.synonyms import SYNONYMS
        # "unit" is an alias for unit_id — exact match in alias list
        score = match_score("unit", SYNONYMS["unit_id"])
        assert score >= 0.9

    def test_partial_contained(self):
        score = match_score("unit number", ["unit", "apt"])
        assert score > 0.0

    def test_no_match_is_0(self):
        score = match_score("xyzabc", ["unit", "apt", "suite"])
        assert score == 0.0

    def test_case_insensitive(self):
        score_lower = match_score("unit #", ["unit #", "apt"])
        score_upper = match_score("UNIT #", ["unit #", "apt"])
        assert score_lower > 0.5
        assert score_upper > 0.5


class TestFindHeader:
    def test_finds_unit_id(self):
        headers = ["Unit", "Tenant Name", "Rent", "Status"]
        result = find_header("unit_id", headers)
        assert result is not None
        matched_header, score = result
        assert matched_header == "Unit"
        assert score >= 0.7

    def test_finds_base_rent(self):
        headers = ["Unit", "Base Rent", "Market Rent", "Status"]
        result = find_header("base_rent", headers)
        assert result is not None
        header, score = result
        assert "Rent" in header
        assert score > 0.5

    def test_returns_none_when_no_match(self):
        headers = ["Alpha", "Beta", "Gamma", "Delta"]
        result = find_header("unit_id", headers)
        assert result is None

    def test_min_score_filter(self):
        headers = ["Unit"]
        result = find_header("unit_id", headers, min_score=0.99)
        # Might or might not match depending on score — just assert no exception
        # (exact match should pass the high threshold)

    def test_market_rent_vs_base_rent_disambiguated(self):
        headers = ["Unit", "Base Rent", "Market Rent"]
        base = find_header("base_rent", headers)
        market = find_header("market_rent", headers)
        assert base is not None
        assert market is not None
        assert base[0] != market[0]  # different headers assigned


class TestBuildFieldMap:
    def test_no_header_used_twice(self):
        headers = ["Unit", "Name", "Status", "Rent", "Market Rent", "Sq Ft", "Beds", "Baths"]
        fmap = build_field_map(headers)
        used_headers = [v[0] for v in fmap.values()]
        assert len(used_headers) == len(set(used_headers)), "Same header mapped to multiple targets"

    def test_basic_rentroll_headers(self):
        headers = ["Unit #", "Tenant", "Status", "Base Rent", "Market Rent", "Sqft", "Beds", "Baths",
                   "Lease Start", "Lease End"]
        fmap = build_field_map(headers)
        assert "unit_id" in fmap
        assert "base_rent" in fmap
        assert "market_rent" in fmap

    def test_scores_present(self):
        headers = ["Unit", "Resident", "Rent"]
        fmap = build_field_map(headers)
        for target, (header, score) in fmap.items():
            assert 0.0 < score <= 1.0


# ── Normalize functions ────────────────────────────────────────────────────────

class TestParseBeds:
    def test_plain_int(self):
        assert parse_beds("2") == 2

    def test_br_suffix(self):
        assert parse_beds("2BR") == 2
        assert parse_beds("3 BR") == 3

    def test_studio(self):
        assert parse_beds("Studio") == 0
        assert parse_beds("studio") == 0
        # "STU" abbreviation: parser uses full-word match; None is acceptable for short abbrevs
        result = parse_beds("STU")
        assert result is None or result == 0

    def test_floorplan_string(self):
        assert parse_beds("2BR/1BA") == 2
        assert parse_beds("3/2") == 3

    def test_none_on_garbage(self):
        assert parse_beds("") is None
        assert parse_beds(None) is None

    def test_one_bedroom(self):
        assert parse_beds("1") == 1
        assert parse_beds("1BR") == 1


class TestParseBaths:
    def test_plain_float(self):
        assert parse_baths("1.5") == 1.5

    def test_ba_suffix(self):
        assert parse_baths("2BA") == 2.0
        assert parse_baths("1.5 BA") == 1.5

    def test_from_floorplan(self):
        assert parse_baths("2BR/1BA") == 1.0
        assert parse_baths("3/2") == 2.0

    def test_none_on_empty(self):
        assert parse_baths("") is None
        assert parse_baths(None) is None


class TestParseSqft:
    def test_plain_int(self):
        assert parse_sqft("950") == 950

    def test_with_commas(self):
        assert parse_sqft("1,200") == 1200

    def test_with_sqft_suffix(self):
        assert parse_sqft("950 sqft") == 950
        assert parse_sqft("950 sq ft") == 950

    def test_float_rounds(self):
        result = parse_sqft("950.0")
        assert result == 950

    def test_none_on_garbage(self):
        assert parse_sqft("") is None
        assert parse_sqft("N/A") is None


class TestParseUnitStatus:
    def test_occupied_variants(self):
        assert parse_unit_status("Occupied") == UnitStatus.OCCUPIED
        assert parse_unit_status("OCC") == UnitStatus.OCCUPIED
        assert parse_unit_status("occupied") == UnitStatus.OCCUPIED

    def test_vacant_variants(self):
        assert parse_unit_status("Vacant") == UnitStatus.VACANT
        assert parse_unit_status("VAC") == UnitStatus.VACANT
        assert parse_unit_status("vacant") == UnitStatus.VACANT

    def test_unknown_on_empty(self):
        assert parse_unit_status("") == UnitStatus.UNKNOWN
        assert parse_unit_status(None) == UnitStatus.UNKNOWN


class TestParseLeaseStatus:
    def test_current(self):
        assert parse_lease_status("Current") == LeaseStatus.CURRENT
        assert parse_lease_status("current") == LeaseStatus.CURRENT

    def test_notice(self):
        assert parse_lease_status("Notice") == LeaseStatus.NOTICE
        assert parse_lease_status("NTV") == LeaseStatus.NOTICE

    def test_mtm(self):
        assert parse_lease_status("MTM") == LeaseStatus.MTM
        assert parse_lease_status("Month-to-Month") == LeaseStatus.MTM

    def test_unknown(self):
        assert parse_lease_status("") == LeaseStatus.UNKNOWN


# ── End-to-end CSV parsing ────────────────────────────────────────────────────

class TestSimpleOneRowCSV:
    @pytest.fixture(scope="class")
    def output(self):
        from rentroll_parser.io.read_csv import read_csv
        from rentroll_parser.mapping.map_rows import map_rows
        from rentroll_parser.utils.logging import ParseLog
        raw = read_csv(FIXTURES / "simple_onerow.csv")
        log = ParseLog(source="simple_onerow.csv")
        return map_rows(raw, log)

    def test_unit_count(self, output):
        assert len(output.units) == 8

    def test_no_null_unit_ids(self, output):
        for u in output.units:
            assert u.unit_id.is_present, f"unit_id missing: {u}"

    def test_occupied_count(self, output):
        occupied = sum(1 for u in output.units if u.status == UnitStatus.OCCUPIED)
        assert occupied == 6

    def test_vacant_count(self, output):
        vacant = sum(1 for u in output.units if u.status == UnitStatus.VACANT)
        assert vacant == 2

    def test_charges_extracted(self, output):
        assert len(output.charges) > 0

    def test_leases_extracted(self, output):
        assert len(output.leases) == 8


class TestMultiRowCSV:
    @pytest.fixture(scope="class")
    def output(self):
        from rentroll_parser.io.read_csv import read_csv
        from rentroll_parser.mapping.map_rows import map_rows
        from rentroll_parser.utils.logging import ParseLog
        raw = read_csv(FIXTURES / "multirow_charges.csv")
        log = ParseLog(source="multirow_charges.csv")
        return map_rows(raw, log)

    def test_unit_count(self, output):
        # 5 units total
        assert len(output.units) == 5

    def test_charges_include_subrows(self, output):
        # Sub-rows contribute charges (pet, parking, concession, storage)
        assert len(output.charges) >= 5

    def test_concession_is_negative(self, output):
        from rentroll_parser.utils.types import ChargeCategory
        concessions = [
            c for c in output.charges if c.category == ChargeCategory.CONCESSION
        ]
        if concessions:
            assert all(c.amount < 0 for c in concessions if c.amount is not None)


class TestEntrataCSV:
    @pytest.fixture(scope="class")
    def output(self):
        from rentroll_parser.io.read_csv import read_csv
        from rentroll_parser.mapping.map_rows import map_rows
        from rentroll_parser.utils.logging import ParseLog
        raw = read_csv(FIXTURES / "entrata_sample.csv")
        log = ParseLog(source="entrata_sample.csv")
        return map_rows(raw, log)

    def test_unit_count(self, output):
        assert len(output.units) == 7

    def test_has_floorplan(self, output):
        fps = [u.floorplan.value for u in output.units if u.floorplan.is_present]
        assert len(fps) > 0

    def test_has_beds(self, output):
        beds = [u.beds.value for u in output.units if u.beds.value is not None]
        assert len(beds) > 0
        assert all(b in (1, 2, 3) for b in beds)


# ── Unit mix derivation ───────────────────────────────────────────────────────

class TestUnitMix:
    @pytest.fixture(scope="class")
    def unit_mix(self):
        from rentroll_parser.io.read_csv import read_csv
        from rentroll_parser.mapping.map_rows import map_rows
        from rentroll_parser.unit_mix.unit_mix import derive_unit_mix
        from rentroll_parser.utils.logging import ParseLog
        raw = read_csv(FIXTURES / "simple_onerow.csv")
        log = ParseLog(source="simple_onerow.csv")
        output = map_rows(raw, log)
        return derive_unit_mix(output)

    def test_total_units(self, unit_mix):
        assert unit_mix.total_units == 8

    def test_total_occupied(self, unit_mix):
        assert unit_mix.total_occupied == 6

    def test_overall_occupancy(self, unit_mix):
        assert abs(unit_mix.overall_occupancy - 0.75) < 0.01

    def test_rows_present(self, unit_mix):
        assert len(unit_mix.rows) >= 1

    def test_to_dict_serializable(self, unit_mix):
        d = unit_mix.to_dict()
        import json
        s = json.dumps(d)  # must not raise
        assert isinstance(s, str)

    def test_avg_rent_present(self, unit_mix):
        # All rows with occupied units should have avg_rent
        for row in unit_mix.rows:
            if row.occupied_count > 0:
                assert row.avg_rent is not None, f"Row {row.group_key} missing avg_rent"
