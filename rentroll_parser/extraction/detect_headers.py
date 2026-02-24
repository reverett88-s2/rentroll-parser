"""Header row detection and data-row segmentation.

Algorithm:
    1. Score each of the first N rows for "header-likeness":
       - fraction of cells that are text (not numeric)
       - fraction of cells that match known rent-roll keywords
       - length diversity (headers vary in length; data rows are more uniform)
    2. Pick the row with the highest score as the primary header row.
    3. Check if the following row is a sub-header (continuation line):
       - mostly blank in the header columns
       - non-empty cells are all short text (≤ 25 chars), not numbers
       - merging them improves keyword coverage
       If yes, merge into a single header list.
    4. Scan for repeated header rows in the body (PDF multi-page artifacts)
       and remove them.
    5. Detect footer rows: rows at the end where the first non-empty cell
       contains "total", "average", "summary", "grand", etc.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from .raw_table import RawTable, SourceMeta

# ── Keyword vocabulary ─────────────────────────────────────────────────────────

_HEADER_KEYWORDS: frozenset[str] = frozenset({
    "unit", "apt", "apartment", "suite", "bldg", "building",
    "floorplan", "floor", "plan", "type", "style", "model",
    "bed", "beds", "br", "bath", "baths", "ba",
    "sqft", "sq", "sf", "size",
    "rent", "market", "current", "actual", "scheduled", "in-place",
    "charge", "charges", "fee",
    "lease", "start", "end", "from", "to", "expire", "expir",
    "move", "tenant", "resident", "name", "occupant",
    "status", "occ", "vac", "vacant", "occupied",
    "concession", "conc", "discount",
    "pet", "parking", "garage", "stor", "amenity", "amenit",
    "utility", "utilities", "trash", "water", "pest",
})

_FOOTER_KEYWORDS: frozenset[str] = frozenset({
    "total", "totals", "grand total", "average", "avg",
    "summary", "subtotal", "sub-total", "count", "property",
})

_NUMERIC_RE = re.compile(r"^-?\$?[\d,]*\.?\d+\)?$")


# ── Helpers ────────────────────────────────────────────────────────────────────

def _is_numeric(s: str) -> bool:
    """Return True if the cell looks like a number or money amount."""
    clean = s.strip().lstrip("(").rstrip(")")
    return bool(_NUMERIC_RE.match(clean))


def _keyword_hit(cell: str) -> bool:
    lower = cell.lower()
    return any(kw in lower for kw in _HEADER_KEYWORDS)


def _score_as_header(row: list[str], min_filled: int = 3) -> float:
    """Score a row as a candidate header (0.0 – 1.0)."""
    non_empty = [c.strip() for c in row if c.strip()]
    if len(non_empty) < min_filled:
        return 0.0

    # Penalize if too many cells look numeric
    numeric_count = sum(1 for c in non_empty if _is_numeric(c))
    numeric_ratio = numeric_count / len(non_empty)
    if numeric_ratio > 0.6:
        return 0.0

    kw_hits = sum(1 for c in non_empty if _keyword_hit(c))
    kw_score = kw_hits / len(non_empty)

    text_score = 1.0 - numeric_ratio

    return 0.6 * kw_score + 0.4 * text_score


@dataclass
class DetectionResult:
    header_row_indices: list[int]          # 0-based indices of header rows in raw grid
    headers:            list[str]          # merged canonical header strings
    data_rows:          list[list[str]]    # clean data rows (strings)
    footer_rows:        list[list[str]]    # detected footer rows
    warnings:           list[str]


def detect_and_segment(
    grid: list[list[str]],
    max_scan_rows: int = 25,
    min_header_score: float = 0.25,
) -> DetectionResult:
    """Detect header row(s), segment data rows, strip footers.

    Parameters
    ----------
    grid : list of rows (each row = list of cell strings).
    max_scan_rows : how many rows to scan for the header.
    min_header_score : minimum score to accept a row as header.

    Returns a DetectionResult.
    """
    warnings: list[str] = []

    if not grid:
        return DetectionResult([], [], [], [], ["Input grid is empty"])

    # ── Step 1: score candidate header rows ────────────────────────────────────
    scores: list[tuple[int, float]] = []
    for i, row in enumerate(grid[:max_scan_rows]):
        score = _score_as_header(row)
        scores.append((i, score))

    best_idx, best_score = max(scores, key=lambda x: x[1])

    if best_score < min_header_score:
        warnings.append(
            f"Header detection confidence low (best score={best_score:.2f} at row {best_idx + 1}). "
            "Treating row 0 as header."
        )
        best_idx = 0

    # ── Step 2: check for sub-header row ──────────────────────────────────────
    header_indices = [best_idx]
    primary_headers = [str(c).strip() for c in grid[best_idx]]

    next_idx = best_idx + 1
    if next_idx < len(grid):
        sub = grid[next_idx]
        sub_non_empty = [(i, s.strip()) for i, s in enumerate(sub) if s.strip()]
        total_cols = max(len(primary_headers), len(sub))
        fill_ratio = len(sub_non_empty) / total_cols if total_cols > 0 else 0

        if fill_ratio < 0.6:   # sparse enough to be a continuation row
            all_text = all(
                len(v) <= 30 and not _is_numeric(v)
                for _, v in sub_non_empty
            )
            if all_text and sub_non_empty:
                # Check if merging improves keyword coverage
                merged_hits = sum(
                    1 for i, v in sub_non_empty
                    if i < len(primary_headers) and _keyword_hit(primary_headers[i] + " " + v)
                )
                orig_hits = sum(1 for h in primary_headers if _keyword_hit(h))
                if merged_hits > orig_hits or any(
                    not _keyword_hit(primary_headers[i])
                    and _keyword_hit(v)
                    for i, v in sub_non_empty if i < len(primary_headers)
                ):
                    header_indices.append(next_idx)
                    for i, v in sub_non_empty:
                        if i < len(primary_headers):
                            existing = primary_headers[i]
                            if existing.startswith("_col_"):
                                primary_headers[i] = v
                            elif v and v.lower() not in existing.lower():
                                primary_headers[i] = f"{existing} {v}".strip()
                    warnings.append(
                        f"Merged sub-header row {next_idx + 1} into primary header row {best_idx + 1}."
                    )

    # ── Step 3: normalise header strings ──────────────────────────────────────
    headers: list[str] = []
    seen: dict[str, int] = {}
    for i, h in enumerate(primary_headers):
        h_clean = " ".join(h.split())  # collapse whitespace
        if not h_clean:
            h_clean = f"_col_{i}"
        # Deduplicate header names (e.g. two "Amount" columns)
        if h_clean in seen:
            seen[h_clean] += 1
            h_clean = f"{h_clean}_{seen[h_clean]}"
        else:
            seen[h_clean] = 0
        headers.append(h_clean)

    data_start = (header_indices[-1] if header_indices else 0) + 1

    # ── Step 4: collect body rows and strip repeated headers + footers ─────────
    data_rows: list[list[str]] = []
    footer_rows: list[list[str]] = []

    primary_header_set = frozenset(h.lower().strip() for h in headers if not h.startswith("_col_"))

    for row in grid[data_start:]:
        row_s = [str(c).strip() for c in row]
        if not any(row_s):
            continue  # skip completely empty rows

        # Detect repeated header rows (PDF page boundaries)
        non_empty_row = [c.lower() for c in row_s if c]
        if non_empty_row:
            kw_overlap = sum(1 for c in non_empty_row if c in primary_header_set)
            if kw_overlap / len(non_empty_row) > 0.5:
                warnings.append("Skipped repeated header row (likely PDF page boundary).")
                continue

        # Detect footer rows
        first_non_empty = next((c.lower() for c in row_s if c), "")
        if any(kw in first_non_empty for kw in _FOOTER_KEYWORDS):
            footer_rows.append(row_s)
            continue

        data_rows.append(row_s)

    return DetectionResult(
        header_row_indices=header_indices,
        headers=headers,
        data_rows=data_rows,
        footer_rows=footer_rows,
        warnings=warnings,
    )


def build_raw_table(
    grid: list[list[str]],
    source_meta: SourceMeta,
    max_scan_rows: int = 25,
) -> RawTable:
    """Convenience: run detection and return a RawTable."""
    result = detect_and_segment(grid, max_scan_rows=max_scan_rows)

    raw_header_rows = [
        [str(c).strip() for c in grid[i]] for i in result.header_row_indices
    ]

    return RawTable(
        headers=result.headers,
        raw_header_rows=raw_header_rows,
        rows=result.data_rows,
        footer_blocks=result.footer_rows,
        source_meta=source_meta,
        warnings=result.warnings,
    )
