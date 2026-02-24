# rentroll-parser

Production-grade multifamily rent roll parser with deterministic pipeline + optional LLM repair.

## Features

- **Format-agnostic**: works on any CSV, Excel (.xlsx/.xls), or PDF rent roll
- **Heuristic header detection**: synonym dictionary maps 25+ field targets across vendor formats (Entrata, Yardi, RealPage, and custom)
- **Multi-row support**: automatically detects multi-row-per-unit formats (charge code + amount sub-rows)
- **Provenance tracking**: every extracted field records its source header, raw cell value, and confidence score
- **Deterministic validation**: 8 built-in rules catch missing unit IDs, date ordering errors, suspicious amounts, and more
- **Optional LLM repair**: bounded 2-iteration repair loop via OpenAI or Anthropic (falls back gracefully without credentials)
- **Unit mix derivation**: groups units by floorplan/bed-bath/sqft bucket with occupancy, rent, and charge metrics
- **Four output files**: `canonical.json`, `unit_mix.json`, `exceptions.json`, `parsing_report.md`

## Installation

```bash
pip install rentroll-parser
```

With PDF support:
```bash
pip install "rentroll-parser[pdf]"
```

With LLM repair support:
```bash
pip install "rentroll-parser[anthropic]"   # or [openai]
```

## Quickstart

### CLI

```bash
rentroll parse rent_roll.xlsx --out ./output
```

This produces four files in `./output/`:

| File | Contents |
|------|----------|
| `canonical.json` | Units, leases, charges with provenance |
| `unit_mix.json` | Floorplan-level aggregate metrics |
| `exceptions.json` | Validation issues with severity and suggestions |
| `parsing_report.md` | Human-readable parsing log |

### CLI Options

```
rentroll parse <INPUT_PATH> [OPTIONS]

Arguments:
  INPUT_PATH    Path to rent roll file (.csv, .xlsx, .xls, .pdf)

Options:
  --out PATH        Output directory (default: same directory as input)
  --sheet TEXT      Sheet name to parse (xlsx/xls only)
  --no-repair       Disable LLM repair loop
  --provider TEXT   LLM provider: openai | anthropic | none
  --api-key TEXT    LLM API key
  --model TEXT      LLM model name
```

### Python API

```python
from rentroll_parser.io.read_xlsx import read_xlsx
from rentroll_parser.mapping.map_rows import map_rows
from rentroll_parser.validation.rules import run_all_rules
from rentroll_parser.unit_mix.unit_mix import derive_unit_mix
from rentroll_parser.utils.logging import ParseLog

# 1. Read file
tables = read_xlsx("rent_roll.xlsx")
raw_table = tables[0]

# 2. Map to canonical schema
log = ParseLog(source_file="rent_roll.xlsx")
output = map_rows(raw_table, log)

# 3. Validate
exceptions = run_all_rules(output)

# 4. Unit mix
unit_mix = derive_unit_mix(output)
print(f"Units: {unit_mix.total_units}, Occupancy: {unit_mix.overall_occupancy:.1%}")

# 5. Serialize
import json
print(json.dumps(unit_mix.to_dict(), indent=2))
```

## LLM Repair

Configure via environment variables:

```bash
export RENTROLL_LLM_PROVIDER=anthropic
export RENTROLL_LLM_API_KEY=sk-ant-...
export RENTROLL_LLM_MODEL=claude-haiku-4-5-20251001   # optional
```

Or via OpenAI:

```bash
export RENTROLL_LLM_PROVIDER=openai
export RENTROLL_LLM_API_KEY=sk-...
export RENTROLL_LLM_MODEL=gpt-4o-mini   # optional
```

When no provider is configured, the repair loop is a no-op — the tool works fully offline.

## Package Structure

```
rentroll_parser/
├── io/
│   ├── read_csv.py         CSV reader (stdlib csv, multi-encoding)
│   ├── read_xlsx.py        Excel reader (openpyxl / xlrd)
│   └── read_pdf.py         PDF reader (camelot / tabula, optional)
├── extraction/
│   ├── raw_table.py        RawTable + SourceMeta dataclasses
│   └── detect_headers.py   Header detection + data segmentation
├── mapping/
│   ├── schema.py           Canonical models: UnitRecord, LeaseRecord, ChargeLine, CanonicalOutput
│   ├── synonyms.py         Synonym dictionary + greedy field mapping
│   ├── normalize.py        Field-level parsers (beds, baths, sqft, status, ...)
│   └── map_rows.py         Single-row and multi-row pipeline
├── validation/
│   ├── rules.py            8 deterministic validation rules
│   └── reconcile_totals.py Footer total reconciliation
├── repair/
│   ├── prompts.py          LLM prompt builders
│   └── repair_loop.py      Provider abstraction + bounded repair loop
├── unit_mix/
│   └── unit_mix.py         Floorplan aggregation + metrics
├── utils/
│   ├── types.py            Enums: UnitStatus, LeaseStatus, ChargeCategory, Confidence
│   ├── money.py            parse_money() → Decimal
│   ├── dates.py            parse_date() → date (10+ formats + Excel serials)
│   └── logging.py          ParseLog → Markdown report
└── cli.py                  Click CLI entry point
```

## Canonical Schema

Every extracted field is wrapped in a `MappedField` that carries provenance:

```json
{
  "value": "1450.00",
  "source_header": "Base Rent",
  "source_cell": "$1,450.00",
  "confidence": 1.0,
  "notes": ""
}
```

The top-level `CanonicalOutput` contains:

```json
{
  "units": [...],
  "leases": [...],
  "charges": [...],
  "metadata": {
    "source_file": "rent_roll.xlsx",
    "units_found": 120,
    "charges_found": 350,
    "warnings": []
  }
}
```

## Header Synonym Mapping

The synonym dictionary covers 25+ field targets, including:

| Target | Example aliases |
|--------|----------------|
| `unit_id` | Unit #, Apt, Suite, Bldg-Unit |
| `base_rent` | Base Rent, Contract Rent, Rent, RNTA |
| `market_rent` | Market Rent, Mkt Rent, Gross Potential |
| `tenant_name` | Resident, Tenant, Occupant, Name |
| `floorplan` | Floorplan, Floor Plan, Unit Type, Style |
| `beds` | Beds, BR, Bedrooms |
| `lease_start` | Lease From, Start Date, Lease Begin |
| `concession` | Concession, Conc, Discount |

Matching uses greedy assignment (no header used twice) with three tiers:
- **Exact match**: score 1.0
- **Header contains alias**: score 0.7
- **Alias contains header**: score 0.5

## Validation Rules

| Rule | Severity | Description |
|------|----------|-------------|
| `unit_id_required` | error | unit_id must be non-null |
| `duplicate_unit_id` | warning | same unit_id appears multiple times |
| `lease_date_order` | error | lease_start must be ≤ lease_end |
| `occupied_missing_tenant` | warning | occupied unit has no tenant name |
| `vacant_has_tenant` | warning | vacant unit has a tenant name |
| `suspicious_money_high` | warning | charge > $50,000 |
| `suspicious_money_low` | warning | charge < –$10,000 |
| `occupied_no_base_rent` | warning | occupied unit has no base_rent charge |
| `low_confidence_field` | warning | field mapped with confidence < 0.4 |
| `total_reconciliation` | warning | parsed total differs from footer total by > 1% |

## Development

```bash
pip install -e ".[dev]"
pytest
```

## Requirements

- Python 3.11+
- `click>=8.1`
- `openpyxl>=3.1` (xlsx)
- `xlrd>=2.0` (legacy xls)
- `pydantic>=2.5`

Optional:
- `camelot-py[cv]` or `tabula-py` (PDF)
- `openai>=1.0` (OpenAI repair)
- `anthropic>=0.40` (Anthropic repair)

## License

MIT
