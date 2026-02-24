"""Prompt builders for the LLM repair loop.

Each function returns a string prompt that can be sent to any LLM provider.
The expected response is a strict JSON object with only the corrected fields.
"""

from __future__ import annotations

import json
from typing import Any, Optional


def build_repair_prompt(
    raw_headers: list[str],
    raw_row: list[str],
    row_index: int,
    rule_name: str,
    rule_message: str,
    affected_field: Optional[str],
    current_value: Any,
    suggestion: Optional[str],
) -> str:
    """Build a minimal repair prompt for a single validation exception.

    The response must be a JSON object containing only the corrected fields
    (e.g. {"lease_start": "2024-01-01", "lease_end": "2024-12-31"}).
    """
    field_hint = f" for field '{affected_field}'" if affected_field else ""
    sugg_hint  = f"\n\nSuggestion from validator: {suggestion}" if suggestion else ""

    return f"""You are a data repair assistant for a multifamily rent roll parser.

A validation rule failed{field_hint} on row {row_index + 1}.

Rule: {rule_name}
Problem: {rule_message}{sugg_hint}

Headers (as a JSON array):
{json.dumps(raw_headers, ensure_ascii=False)}

Raw row data (as a JSON array matching the headers):
{json.dumps(raw_row, ensure_ascii=False)}

Current parsed value of '{affected_field}': {json.dumps(str(current_value))}

Task: Return ONLY a JSON object with corrected field values. Include ONLY the
fields that need to be fixed. Use these exact field names:
  - unit_id, building, floorplan, beds, baths, sqft, unit_status
  - tenant_name, lease_start (YYYY-MM-DD), lease_end (YYYY-MM-DD)
  - move_in (YYYY-MM-DD), move_out (YYYY-MM-DD), lease_status
  - base_rent (numeric), market_rent (numeric)

Do NOT include explanations, markdown, or extra text — respond with raw JSON only.
Example: {{"lease_start": "2024-01-15", "lease_end": "2024-12-31"}}"""


def build_field_detection_prompt(
    raw_headers: list[str],
    sample_rows: list[list[str]],
) -> str:
    """Ask the LLM to identify column mappings for an unknown format.

    Returns a JSON object mapping canonical field names to column indices (0-based).
    """
    sample_str = json.dumps(sample_rows[:5], ensure_ascii=False, indent=2)

    return f"""You are helping to map rent roll spreadsheet columns to canonical field names.

Headers (0-indexed):
{json.dumps(list(enumerate(raw_headers)), ensure_ascii=False, indent=2)}

Sample data rows (first 5, as arrays matching the headers):
{sample_str}

Task: Return a JSON object mapping canonical field names to 0-based column indices.
Use these canonical field names (only include what you can identify):
  unit_id, building, floorplan, beds, baths, sqft, unit_status,
  tenant_name, lease_start, lease_end, move_in, move_out, lease_status,
  market_rent, base_rent, concession, pet_rent, parking, storage,
  amenity, utility, other_income

Example: {{"unit_id": 0, "floorplan": 2, "beds": 3, "base_rent": 8}}

Respond with raw JSON only — no explanations or markdown."""
