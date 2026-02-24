"""CSV file reader → RawTable.

Reads a CSV file using the standard library csv module and passes the
resulting grid through detect_and_segment to build a RawTable.

Encoding detection order:
    1. utf-8-sig  (handles BOM from Excel-exported CSVs)
    2. utf-8
    3. latin-1    (covers Windows-1252 superset)
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Union

from ..extraction.detect_headers import build_raw_table
from ..extraction.raw_table import RawTable, SourceMeta

_ENCODINGS = ["utf-8-sig", "utf-8", "latin-1"]


def read_csv(path: Union[str, Path]) -> RawTable:
    """Read a CSV file and return a RawTable.

    Parameters
    ----------
    path : path-like pointing to a .csv file.

    Returns
    -------
    RawTable ready for the mapping stage.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"CSV file not found: {path}")

    text = _read_text(path)
    grid = _parse_grid(text)

    meta = SourceMeta(
        file_path=str(path),
        file_type="csv",
    )
    return build_raw_table(grid, meta)


# ── Helpers ────────────────────────────────────────────────────────────────────

def _read_text(path: Path) -> str:
    """Try multiple encodings, return decoded text."""
    for enc in _ENCODINGS:
        try:
            return path.read_text(encoding=enc)
        except (UnicodeDecodeError, LookupError):
            continue
    # Last resort: ignore undecodable bytes
    return path.read_text(encoding="latin-1", errors="replace")


def _parse_grid(text: str) -> list[list[str]]:
    """Parse CSV text into a list-of-rows list-of-cells grid."""
    # Sniff dialect (comma vs tab vs pipe)
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t|;")
    except csv.Error:
        dialect = csv.excel  # type: ignore[assignment]

    reader = csv.reader(io.StringIO(text), dialect)
    grid: list[list[str]] = []
    for row in reader:
        # Normalise: strip each cell, keep structure
        grid.append([cell.strip() for cell in row])

    return grid
