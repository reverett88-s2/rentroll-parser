"""Rent Roll Parser — production-grade multifamily rent roll ingestion pipeline.

Pipeline stages:
    1. IO          – read CSV / XLSX / PDF into a lossless RawTable
    2. Extraction  – detect header rows, segment data rows
    3. Mapping     – synonym-based column mapping + normalization
    4. Validation  – deterministic rule checks
    5. Repair      – optional LLM-assisted repair loop
    6. Unit Mix    – aggregate to floorplan-level metrics
    7. Output      – canonical.json / unit_mix.json / exceptions.json / parsing_report.md
"""

__version__ = "0.1.0"
