"""Excel (.xlsx / .xls) file reader → RawTable.

Uses openpyxl for .xlsx and xlrd for legacy .xls files.
Returns one RawTable per sheet (only non-empty sheets).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Union

from ..extraction.detect_headers import build_raw_table
from ..extraction.raw_table import RawTable, SourceMeta

# Number of leading rows to skip if they appear to be a report title block.
# Excel rent rolls often have 4-8 rows of title / property info before the header.
_MAX_TITLE_ROWS = 12


def read_xlsx(path: Union[str, Path], sheet_name: str | None = None) -> list[RawTable]:
    """Read an .xlsx (or .xls) file and return one RawTable per usable sheet.

    Parameters
    ----------
    path :       path to the Excel file.
    sheet_name : if provided, only process the named sheet.

    Returns
    -------
    list[RawTable] — one entry per non-empty sheet.
    Raises FileNotFoundError if the file does not exist.
    Raises ImportError if the required library is not installed.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Excel file not found: {path}")

    suffix = path.suffix.lower()
    if suffix == ".xls":
        return _read_xls(path, sheet_name)
    return _read_xlsx(path, sheet_name)


# ── .xlsx via openpyxl ────────────────────────────────────────────────────────

def _read_xlsx(path: Path, sheet_name: str | None) -> list[RawTable]:
    try:
        import openpyxl
    except ImportError:
        raise ImportError("openpyxl is required for .xlsx files. Run: pip install openpyxl")

    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    sheet_names = [sheet_name] if sheet_name else wb.sheetnames

    results: list[RawTable] = []
    for name in sheet_names:
        if name not in wb.sheetnames:
            continue
        ws = wb[name]
        grid = _ws_to_grid(ws)
        if not _has_content(grid):
            continue
        meta = SourceMeta(file_path=str(path), file_type="xlsx", sheet_name=name)
        results.append(build_raw_table(grid, meta))

    wb.close()
    return results


def _ws_to_grid(ws: Any) -> list[list[str]]:
    """Convert an openpyxl worksheet to a list-of-rows list-of-strings grid."""
    import datetime

    grid: list[list[str]] = []
    for row in ws.iter_rows(values_only=True):
        str_row: list[str] = []
        for cell in row:
            str_row.append(_cell_to_str(cell))
        grid.append(str_row)

    return _trim_trailing_empty_rows(grid)


def _cell_to_str(value: Any) -> str:
    """Convert an openpyxl cell value to a plain string."""
    import datetime

    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        # Avoid scientific notation for large integers (unit IDs, etc.)
        if isinstance(value, float) and value == int(value):
            return str(int(value))
        return str(value)
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    return str(value).strip()


# ── .xls via xlrd ─────────────────────────────────────────────────────────────

def _read_xls(path: Path, sheet_name: str | None) -> list[RawTable]:
    try:
        import xlrd
    except ImportError:
        raise ImportError("xlrd is required for .xls files. Run: pip install xlrd")

    wb = xlrd.open_workbook(str(path))
    sheet_names = [sheet_name] if sheet_name else wb.sheet_names()

    results: list[RawTable] = []
    for name in sheet_names:
        try:
            ws = wb.sheet_by_name(name)
        except xlrd.biffh.XLRDError:
            continue
        grid = _xlrd_sheet_to_grid(ws, wb)
        if not _has_content(grid):
            continue
        meta = SourceMeta(file_path=str(path), file_type="xls", sheet_name=name)
        results.append(build_raw_table(grid, meta))

    return results


def _xlrd_sheet_to_grid(ws: Any, wb: Any) -> list[list[str]]:
    """Convert an xlrd sheet to a list-of-rows list-of-strings grid."""
    import xlrd

    grid: list[list[str]] = []
    for rx in range(ws.nrows):
        str_row: list[str] = []
        for cx in range(ws.ncols):
            cell = ws.cell(rx, cx)
            if cell.ctype == xlrd.XL_CELL_DATE:
                try:
                    dt = xlrd.xldate_as_datetime(cell.value, wb.datemode)
                    str_row.append(dt.date().isoformat())
                except Exception:
                    str_row.append(str(cell.value))
            elif cell.ctype == xlrd.XL_CELL_NUMBER:
                v = cell.value
                str_row.append(str(int(v)) if v == int(v) else str(v))
            elif cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                str_row.append("")
            else:
                str_row.append(str(cell.value).strip())
        grid.append(str_row)

    return _trim_trailing_empty_rows(grid)


# ── Shared helpers ─────────────────────────────────────────────────────────────

def _has_content(grid: list[list[str]]) -> bool:
    """Return True if the grid has at least one non-empty cell."""
    return any(any(cell for cell in row) for row in grid)


def _trim_trailing_empty_rows(grid: list[list[str]]) -> list[list[str]]:
    """Remove trailing all-empty rows from the bottom of the grid."""
    while grid and not any(cell for cell in grid[-1]):
        grid.pop()
    return grid
