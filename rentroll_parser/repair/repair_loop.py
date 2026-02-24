"""LLM-assisted repair loop.

Iterates over validation exceptions, calls the configured LLM for each,
applies patches, and re-runs validation. Bounded to MAX_ITERATIONS.

Provider abstraction:
    The LLMClient protocol is provider-agnostic. Concrete implementations
    are selected based on RENTROLL_LLM_PROVIDER env var:
        - "openai"      → OpenAI chat completions
        - "anthropic"   → Anthropic messages API
        - "none" / ""   → no-op (returns None for all calls)

Configuration via environment variables:
    RENTROLL_LLM_PROVIDER   openai | anthropic | none
    RENTROLL_LLM_API_KEY    API key
    RENTROLL_LLM_MODEL      optional model override
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Optional, Protocol

from ..extraction.raw_table import RawTable
from ..mapping.schema import CanonicalOutput, MappedField
from ..utils.dates import parse_date
from ..utils.logging import ParseLog
from ..utils.money import parse_money
from ..utils.types import LeaseStatus, UnitStatus
from .prompts import build_repair_prompt

MAX_ITERATIONS = 2


# ── Provider protocol ──────────────────────────────────────────────────────────

class LLMClient(Protocol):
    def complete(self, prompt: str, max_tokens: int = 512) -> Optional[str]:
        """Send a prompt, return response text or None on failure."""
        ...


# ── Concrete providers ─────────────────────────────────────────────────────────

class _NoOpClient:
    def complete(self, prompt: str, max_tokens: int = 512) -> Optional[str]:
        return None


class _OpenAIClient:
    def __init__(self, api_key: str, model: str) -> None:
        try:
            import openai
            self._client = openai.OpenAI(api_key=api_key)
            self._model  = model
        except ImportError:
            raise ImportError("openai package not installed. Run: pip install rentroll-parser[openai]")

    def complete(self, prompt: str, max_tokens: int = 512) -> Optional[str]:
        try:
            resp = self._client.chat.completions.create(
                model=self._model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=max_tokens,
                temperature=0,
            )
            return resp.choices[0].message.content or None
        except Exception as e:
            return None


class _AnthropicClient:
    def __init__(self, api_key: str, model: str) -> None:
        try:
            import anthropic
            self._client = anthropic.Anthropic(api_key=api_key)
            self._model  = model
        except ImportError:
            raise ImportError(
                "anthropic package not installed. Run: pip install rentroll-parser[anthropic]"
            )

    def complete(self, prompt: str, max_tokens: int = 512) -> Optional[str]:
        try:
            msg = self._client.messages.create(
                model=self._model,
                max_tokens=max_tokens,
                messages=[{"role": "user", "content": prompt}],
            )
            return msg.content[0].text if msg.content else None
        except Exception:
            return None


def _make_client(
    provider: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
) -> LLMClient:
    """Construct the appropriate LLM client from env vars or explicit args."""
    provider = (provider or os.environ.get("RENTROLL_LLM_PROVIDER", "none")).lower().strip()
    api_key  = api_key  or os.environ.get("RENTROLL_LLM_API_KEY", "")
    model    = model    or os.environ.get("RENTROLL_LLM_MODEL", "")

    if provider == "openai":
        return _OpenAIClient(api_key, model or "gpt-4o-mini")
    if provider == "anthropic":
        return _AnthropicClient(api_key, model or "claude-haiku-4-5-20251001")
    return _NoOpClient()


# ── JSON extraction ────────────────────────────────────────────────────────────

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def _extract_json(text: str) -> Optional[dict]:
    """Extract a JSON object from LLM response text."""
    # Try to strip markdown fences
    m = _JSON_FENCE_RE.search(text)
    if m:
        text = m.group(1).strip()
    else:
        # Find first { ... }
        start = text.find("{")
        end   = text.rfind("}") + 1
        if start >= 0 and end > start:
            text = text[start:end]

    try:
        result = json.loads(text)
        if isinstance(result, dict):
            return result
    except (json.JSONDecodeError, ValueError):
        pass
    return None


# ── Patch application ──────────────────────────────────────────────────────────

def _apply_patch(output: CanonicalOutput, exception: dict, patch: dict) -> CanonicalOutput:
    """Apply an LLM-provided patch to the relevant UnitRecord / LeaseRecord."""
    uid: Optional[str] = exception.get("unit_id")
    if uid is None:
        return output

    _UNIT_FIELDS   = {"unit_id", "building", "floorplan", "beds", "baths", "sqft", "unit_status"}
    _LEASE_FIELDS  = {"tenant_name", "lease_start", "lease_end", "move_in", "move_out",
                      "lease_status", "market_rent"}

    def _mf(value: Any, notes: str = "LLM repair") -> MappedField:
        return MappedField(value=value, confidence=0.85, notes=notes)

    for u in output.units:
        if str(u.unit_id.value) != uid:
            continue
        for field, raw_val in patch.items():
            if field not in _UNIT_FIELDS:
                continue
            if field == "unit_status":
                from ..mapping.normalize import parse_unit_status
                u.unit_status = _mf(parse_unit_status(raw_val))
            elif field == "beds":
                from ..mapping.normalize import parse_beds
                u.beds = _mf(parse_beds(raw_val))
            elif field == "baths":
                from ..mapping.normalize import parse_baths
                u.baths = _mf(parse_baths(raw_val))
            elif field == "sqft":
                from ..mapping.normalize import parse_sqft
                u.sqft = _mf(parse_sqft(raw_val))
            else:
                setattr(u, field, _mf(str(raw_val).strip() or None))

    for lr in output.leases:
        if lr.unit_id != uid:
            continue
        for field, raw_val in patch.items():
            if field not in _LEASE_FIELDS:
                continue
            if field in ("lease_start", "lease_end", "move_in", "move_out"):
                lr.__dict__[field] = _mf(parse_date(raw_val))
            elif field == "lease_status":
                from ..mapping.normalize import parse_lease_status
                lr.lease_status = _mf(parse_lease_status(raw_val))
            elif field == "market_rent":
                lr.market_rent = _mf(parse_money(raw_val))
            elif field == "tenant_name":
                lr.tenant_name = _mf(str(raw_val).strip() or None)

    return output


# ── Main repair loop ───────────────────────────────────────────────────────────

def run_repair_loop(
    output: CanonicalOutput,
    exceptions: list[dict],
    raw_table: RawTable,
    log: ParseLog,
    *,
    provider: Optional[str] = None,
    api_key: Optional[str]  = None,
    model: Optional[str]    = None,
) -> tuple[CanonicalOutput, list[dict], int]:
    """Run the repair loop.

    Parameters
    ----------
    output:     CanonicalOutput to patch.
    exceptions: List of exception dicts from validation.
    raw_table:  Original RawTable (for raw row access).
    log:        ParseLog for recording decisions.
    provider/api_key/model: LLM configuration (defaults to env vars).

    Returns
    -------
    (patched_output, remaining_exceptions, repairs_made)
    """
    client = _make_client(provider=provider, api_key=api_key, model=model)

    if isinstance(client, _NoOpClient):
        log.info("Repair", "LLM repair disabled (provider=none)")
        return output, exceptions, 0

    log.info("Repair", f"Starting LLM repair loop — {len(exceptions)} exceptions, max {MAX_ITERATIONS} iterations")

    repairs_made = 0
    remaining = list(exceptions)

    for iteration in range(1, MAX_ITERATIONS + 1):
        if not remaining:
            break

        log.info("Repair", f"Iteration {iteration}: attempting to repair {len(remaining)} exceptions")
        still_failing: list[dict] = []

        for exc in remaining:
            raw_row_idx: Optional[int] = exc.get("raw_row")
            if raw_row_idx is None:
                still_failing.append(exc)
                continue

            raw_row = raw_table.rows[raw_row_idx] if raw_row_idx < len(raw_table.rows) else []

            prompt = build_repair_prompt(
                raw_headers=raw_table.headers,
                raw_row=raw_row,
                row_index=raw_row_idx,
                rule_name=exc.get("rule", "unknown"),
                rule_message=exc.get("message", ""),
                affected_field=exc.get("field"),
                current_value=exc.get("value"),
                suggestion=exc.get("suggestion"),
            )

            response = client.complete(prompt, max_tokens=256)
            if response is None:
                still_failing.append(exc)
                log.warn("Repair", f"LLM returned no response for exception: {exc.get('rule')}", row=raw_row_idx)
                continue

            patch = _extract_json(response)
            if not patch:
                still_failing.append(exc)
                log.warn("Repair", f"Could not parse LLM response as JSON", row=raw_row_idx,
                         detail=response[:200])
                continue

            output = _apply_patch(output, exc, patch)
            repairs_made += 1
            log.info("Repair", f"Applied patch for '{exc.get('rule')}' on unit {exc.get('unit_id')}", row=raw_row_idx,
                     detail=str(patch))

        # Re-run validation on patched output
        from ..validation.rules import run_all_rules
        new_exceptions = run_all_rules(output)
        remaining = [e for e in new_exceptions if e.get("severity") == "error"]

        if remaining:
            log.warn("Repair", f"{len(remaining)} error-level exceptions remain after iteration {iteration}")
        else:
            log.info("Repair", "All error-level exceptions resolved")
            break

    return output, remaining, repairs_made
