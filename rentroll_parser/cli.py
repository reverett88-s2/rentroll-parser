"""Command-line interface for the rent roll parser.

Usage:
    rentroll parse <input_path> [OPTIONS]

Options:
    --out PATH          Output directory (default: same directory as input file)
    --sheet TEXT        Sheet name to parse (xlsx/xls only; default: first sheet)
    --no-repair         Skip LLM repair loop even if provider is configured
    --provider TEXT     LLM provider override: openai | anthropic | none
    --api-key TEXT      LLM API key override
    --model TEXT        LLM model override

Output files written to --out directory:
    canonical.json      Canonical units, leases, charges
    unit_mix.json       Aggregated floorplan metrics
    exceptions.json     Validation exceptions
    parsing_report.md   Human-readable parsing report
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

import click

from .extraction.raw_table import RawTable
from .mapping.map_rows import map_rows
from .mapping.schema import CanonicalOutput
from .repair.repair_loop import run_repair_loop
from .unit_mix.unit_mix import derive_unit_mix
from .utils.logging import ParseLog
from .validation.reconcile_totals import reconcile_totals
from .validation.rules import run_all_rules


# ── CLI definition ─────────────────────────────────────────────────────────────

@click.group()
def main() -> None:
    """Rent Roll Parser — extract structured data from multifamily rent rolls."""


@main.command("parse")
@click.argument("input_path", type=click.Path(exists=True, dir_okay=False))
@click.option("--out", "output_dir", default=None, help="Output directory (default: same as input)")
@click.option("--sheet", "sheet_name", default=None, help="Sheet name (xlsx/xls only)")
@click.option("--no-repair", "no_repair", is_flag=True, default=False, help="Disable LLM repair loop")
@click.option("--provider", "provider", default=None, help="LLM provider: openai | anthropic | none")
@click.option("--api-key", "api_key", default=None, help="LLM API key")
@click.option("--model", "model", default=None, help="LLM model name")
def parse_command(
    input_path: str,
    output_dir: Optional[str],
    sheet_name: Optional[str],
    no_repair: bool,
    provider: Optional[str],
    api_key: Optional[str],
    model: Optional[str],
) -> None:
    """Parse a rent roll file and write structured output."""
    src = Path(input_path)
    out = Path(output_dir) if output_dir else src.parent
    out.mkdir(parents=True, exist_ok=True)

    log = ParseLog(source=str(src))
    log.info("CLI", f"Parsing: {src}")

    # ── 1. Read file ──────────────────────────────────────────────────────────
    tables = _load_file(src, sheet_name, log)
    if not tables:
        click.echo(f"ERROR: No tables extracted from {src}", err=True)
        sys.exit(1)

    if len(tables) > 1:
        log.warn("CLI", f"Multiple tables/sheets found; processing all {len(tables)}")

    # Process first table (most rent rolls are single-sheet)
    # For multi-sheet files, process each and merge
    if len(tables) == 1:
        raw_table = tables[0]
        output = _run_pipeline(raw_table, log, no_repair, provider, api_key, model)
    else:
        output = _merge_tables(tables, log, no_repair, provider, api_key, model)

    # ── 2. Validate & repair ─────────────────────────────────────────────────
    exceptions = run_all_rules(output)
    log.info("Validation", f"{len(exceptions)} exceptions found")

    # ── 3. Derive unit mix ───────────────────────────────────────────────────
    unit_mix = derive_unit_mix(output)

    # ── 4. Write output files ────────────────────────────────────────────────
    _write_outputs(out, output, unit_mix, exceptions, log)

    click.echo(f"Done. Output written to: {out}")
    click.echo(f"  Units:      {output.metadata.units_found}")
    click.echo(f"  Charges:    {output.metadata.charges_found}")
    click.echo(f"  Exceptions: {len(exceptions)}")
    click.echo(f"  Occupancy:  {unit_mix.overall_occupancy:.1%}")


# ── File loading ───────────────────────────────────────────────────────────────

def _load_file(src: Path, sheet_name: Optional[str], log: ParseLog) -> list[RawTable]:
    """Load source file into one or more RawTables."""
    suffix = src.suffix.lower()

    if suffix == ".csv":
        from .io.read_csv import read_csv
        log.info("IO", "Reading CSV file")
        return [read_csv(src)]

    if suffix in (".xlsx", ".xls"):
        from .io.read_xlsx import read_xlsx
        log.info("IO", f"Reading Excel file (sheet={sheet_name or 'all'})")
        tables = read_xlsx(src, sheet_name=sheet_name)
        if not tables:
            log.warn("IO", "No usable sheets found in Excel file")
        return tables

    if suffix == ".pdf":
        from .io.read_pdf import read_pdf
        log.info("IO", "Reading PDF file")
        try:
            return read_pdf(src)
        except ImportError as e:
            click.echo(f"ERROR: {e}", err=True)
            sys.exit(1)

    # Attempt CSV for unknown extensions
    log.warn("IO", f"Unknown extension '{suffix}'; attempting CSV parse")
    from .io.read_csv import read_csv
    return [read_csv(src)]


# ── Pipeline ───────────────────────────────────────────────────────────────────

def _run_pipeline(
    raw_table: RawTable,
    log: ParseLog,
    no_repair: bool,
    provider: Optional[str],
    api_key: Optional[str],
    model: Optional[str],
) -> CanonicalOutput:
    """Map → validate → (repair) → return CanonicalOutput."""
    output = map_rows(raw_table, log)
    log.info("Mapping", f"Extracted {output.metadata.units_found} units, {output.metadata.charges_found} charges")

    # Footer reconciliation (non-fatal, adds warnings)
    totals_exc = reconcile_totals(output, raw_table)
    for exc in totals_exc:
        log.warn("Reconcile", exc["message"])

    if not no_repair:
        exceptions = run_all_rules(output)
        errors = [e for e in exceptions if e.get("severity") == "error"]
        if errors:
            output, _, repairs = run_repair_loop(
                output, errors, raw_table, log,
                provider=provider, api_key=api_key, model=model,
            )
            log.info("Repair", f"Repair loop complete — {repairs} patches applied")

    return output


def _merge_tables(
    tables: list[RawTable],
    log: ParseLog,
    no_repair: bool,
    provider: Optional[str],
    api_key: Optional[str],
    model: Optional[str],
) -> CanonicalOutput:
    """Process multiple tables and merge into one CanonicalOutput."""
    from .mapping.schema import CanonicalOutput, ParsingMetadata

    all_units, all_leases, all_charges = [], [], []
    all_warnings: list[str] = []

    for i, tbl in enumerate(tables):
        sheet = tbl.source_meta.sheet_name or f"table_{i}"
        log.info("IO", f"Processing sheet/table: {sheet}")
        sub = _run_pipeline(tbl, log, no_repair, provider, api_key, model)
        all_units.extend(sub.units)
        all_leases.extend(sub.leases)
        all_charges.extend(sub.charges)
        all_warnings.extend(sub.metadata.warnings)

    meta = ParsingMetadata(
        source_file=tables[0].source_meta.file_path,
        total_raw_rows=sum(t.num_rows() for t in tables),
        data_rows_parsed=sum(t.num_rows() for t in tables),
        units_found=len(all_units),
        charges_found=len(all_charges),
        warnings=all_warnings,
    )
    return CanonicalOutput(units=all_units, leases=all_leases, charges=all_charges, metadata=meta)


# ── Output writing ─────────────────────────────────────────────────────────────

def _write_outputs(
    out: Path,
    output: CanonicalOutput,
    unit_mix: object,
    exceptions: list[dict],
    log: ParseLog,
) -> None:
    """Write the four output files."""
    # canonical.json
    canonical_path = out / "canonical.json"
    canonical_path.write_text(
        json.dumps(output.to_dict(), indent=2, default=str),
        encoding="utf-8",
    )

    # unit_mix.json
    mix_path = out / "unit_mix.json"
    mix_path.write_text(
        json.dumps(unit_mix.to_dict(), indent=2, default=str),  # type: ignore[union-attr]
        encoding="utf-8",
    )

    # exceptions.json
    exc_path = out / "exceptions.json"
    exc_path.write_text(
        json.dumps(exceptions, indent=2, default=str),
        encoding="utf-8",
    )

    # parsing_report.md
    report_path = out / "parsing_report.md"
    report_path.write_text(log.to_markdown(), encoding="utf-8")


if __name__ == "__main__":
    main()
