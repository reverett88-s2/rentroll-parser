"""PDF file reader → list[RawTable].

Attempts to extract tables from a PDF using camelot-py (preferred) or
tabula-py (fallback). Both are optional; if neither is installed, raises
ImportError with installation instructions.

Usage:
    tables = read_pdf("rent_roll.pdf")   # list[RawTable], one per page/table

Install optional dependencies:
    pip install "rentroll-parser[pdf]"   # installs camelot-py[cv]
"""

from __future__ import annotations

from pathlib import Path
from typing import Union

from ..extraction.detect_headers import build_raw_table
from ..extraction.raw_table import RawTable, SourceMeta


def read_pdf(path: Union[str, Path]) -> list[RawTable]:
    """Extract tables from a PDF and return one RawTable per detected table.

    Parameters
    ----------
    path : path to the PDF file.

    Returns
    -------
    list[RawTable] — one entry per table extracted.  May be empty if no
    tables are found.

    Raises
    ------
    FileNotFoundError if the file does not exist.
    ImportError if neither camelot-py nor tabula-py is installed.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"PDF file not found: {path}")

    # Try camelot first (higher accuracy for bordered/lattice tables)
    try:
        return _read_with_camelot(path)
    except ImportError:
        pass

    # Fall back to tabula
    try:
        return _read_with_tabula(path)
    except ImportError:
        pass

    raise ImportError(
        "PDF extraction requires camelot-py or tabula-py. "
        'Install with: pip install "rentroll-parser[pdf]"'
    )


# ── camelot backend ───────────────────────────────────────────────────────────

def _read_with_camelot(path: Path) -> list[RawTable]:
    import camelot  # type: ignore[import]

    results: list[RawTable] = []

    # Try lattice mode first (bordered tables), then stream (borderless)
    for flavor in ("lattice", "stream"):
        try:
            tables = camelot.read_pdf(str(path), pages="all", flavor=flavor)
        except Exception:
            continue

        for t in tables:
            df = t.df
            grid: list[list[str]] = [
                [str(cell).strip() for cell in row]
                for row in df.values.tolist()
            ]
            if not _has_content(grid):
                continue
            meta = SourceMeta(
                file_path=str(path),
                file_type="pdf",
                page_numbers=[t.page],
                extra={"flavor": flavor, "accuracy": t.accuracy},
            )
            results.append(build_raw_table(grid, meta))

        if results:
            return results

    return results


# ── tabula backend ────────────────────────────────────────────────────────────

def _read_with_tabula(path: Path) -> list[RawTable]:
    import tabula  # type: ignore[import]
    import pandas as pd  # type: ignore[import]

    try:
        dfs = tabula.read_pdf(
            str(path),
            pages="all",
            multiple_tables=True,
            pandas_options={"dtype": str, "keep_default_na": False},
        )
    except Exception as e:
        raise RuntimeError(f"tabula failed to read {path}: {e}") from e

    results: list[RawTable] = []
    for i, df in enumerate(dfs):
        if df is None or df.empty:
            continue
        # Include column headers as first row so detect_and_segment can find them
        header_row = [str(c).strip() for c in df.columns]
        data_rows = [
            [str(cell).strip() for cell in row]
            for row in df.values.tolist()
        ]
        grid = [header_row] + data_rows
        if not _has_content(grid):
            continue
        meta = SourceMeta(
            file_path=str(path),
            file_type="pdf",
            extra={"backend": "tabula", "table_index": i},
        )
        results.append(build_raw_table(grid, meta))

    return results


# ── Shared helpers ─────────────────────────────────────────────────────────────

def _has_content(grid: list[list[str]]) -> bool:
    return any(any(cell for cell in row) for row in grid)
