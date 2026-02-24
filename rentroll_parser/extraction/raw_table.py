"""Lossless raw table representation.

Everything extracted from the source file is preserved here before any
normalization or mapping. Downstream stages operate on these objects.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class SourceMeta:
    """Provenance for the source file."""
    file_path:   str
    file_type:   str                # "csv" | "xlsx" | "pdf"
    sheet_name:  Optional[str] = None
    page_numbers: list[int] = field(default_factory=list)
    extra:       dict[str, Any] = field(default_factory=dict)


@dataclass
class RawTable:
    """A lossless rectangular representation of the source data.

    Attributes:
        headers:       canonical header strings detected by the extraction layer.
                       These are NOT the raw cell strings — they've been cleaned
                       (whitespace collapsed, multi-row merged).
        raw_header_rows: the actual row(s) from which headers were derived
                         (list of row-lists of raw cell strings).
        rows:          data rows as lists of raw cell strings.
                       Shape: len(rows) × len(headers).
                       Cells are str; None / blank cells stored as "".
        footer_blocks: rows detected as totals / notes, preserved verbatim.
        source_meta:   file provenance.
        warnings:      any issues detected during extraction.
    """
    headers:          list[str]
    raw_header_rows:  list[list[str]]
    rows:             list[list[str]]
    footer_blocks:    list[list[str]] = field(default_factory=list)
    source_meta:      SourceMeta = field(default_factory=lambda: SourceMeta("", "csv"))
    warnings:         list[str] = field(default_factory=list)

    # ── Convenience ───────────────────────────────────────────────────────────

    def num_rows(self) -> int:
        return len(self.rows)

    def num_cols(self) -> int:
        return len(self.headers)

    def cell(self, row_idx: int, col_idx: int) -> str:
        """Safe cell access — returns '' if out of bounds."""
        if row_idx >= len(self.rows):
            return ""
        row = self.rows[row_idx]
        if col_idx >= len(row):
            return ""
        return row[col_idx] or ""

    def col_values(self, col_idx: int) -> list[str]:
        """Return all cell values for a column."""
        return [self.cell(r, col_idx) for r in range(self.num_rows())]

    def to_dicts(self) -> list[dict[str, str]]:
        """Return rows as list of {header: cell} dicts."""
        result = []
        for row in self.rows:
            d: dict[str, str] = {}
            for i, h in enumerate(self.headers):
                d[h] = row[i] if i < len(row) else ""
            result.append(d)
        return result
