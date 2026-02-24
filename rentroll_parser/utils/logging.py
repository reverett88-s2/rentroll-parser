"""Structured parse-time logging that feeds into parsing_report.md.

ParseLog accumulates events during the pipeline and can dump them as markdown.
Events have a level (INFO / WARN / ERROR) and a stage label so the report
is organized by pipeline stage.
"""

from __future__ import annotations

import textwrap
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class Level(str, Enum):
    INFO  = "INFO"
    WARN  = "WARN"
    ERROR = "ERROR"


@dataclass
class LogEvent:
    level:   Level
    stage:   str
    message: str
    detail:  Optional[str] = None
    row_ref: Optional[int] = None   # 0-based raw row index, if applicable


@dataclass
class ParseLog:
    source: str = ""
    events: list[LogEvent] = field(default_factory=list)
    _started: datetime = field(default_factory=datetime.now, repr=False)

    # ── Logging helpers ────────────────────────────────────────────────────────

    def info(self, stage: str, message: str, detail: str = "", row: Optional[int] = None) -> None:
        self.events.append(LogEvent(Level.INFO, stage, message, detail or None, row))

    def warn(self, stage: str, message: str, detail: str = "", row: Optional[int] = None) -> None:
        self.events.append(LogEvent(Level.WARN, stage, message, detail or None, row))

    def error(self, stage: str, message: str, detail: str = "", row: Optional[int] = None) -> None:
        self.events.append(LogEvent(Level.ERROR, stage, message, detail or None, row))

    # ── Report generation ──────────────────────────────────────────────────────

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {"INFO": 0, "WARN": 0, "ERROR": 0}
        for e in self.events:
            out[e.level] = out.get(e.level, 0) + 1
        return out

    def to_markdown(self, stats: Optional[dict] = None) -> str:
        """Render the log as a human-readable Markdown report."""
        lines: list[str] = []
        elapsed = (datetime.now() - self._started).total_seconds()

        lines.append("# Rent Roll Parsing Report")
        lines.append("")
        lines.append(f"**Source:** `{self.source}`  ")
        lines.append(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  ")
        lines.append(f"**Elapsed:** {elapsed:.2f}s  ")
        lines.append("")

        # Summary stats
        if stats:
            lines.append("## Summary")
            lines.append("")
            lines.append("| Metric | Value |")
            lines.append("| --- | --- |")
            for k, v in stats.items():
                lines.append(f"| {k} | {v} |")
            lines.append("")

        # Event counts
        c = self.counts()
        lines.append("## Event Counts")
        lines.append("")
        lines.append(f"- INFO: {c['INFO']}")
        lines.append(f"- WARN: {c['WARN']}")
        lines.append(f"- ERROR: {c['ERROR']}")
        lines.append("")

        # Group events by stage
        by_stage: dict[str, list[LogEvent]] = {}
        for ev in self.events:
            by_stage.setdefault(ev.stage, []).append(ev)

        lines.append("## Pipeline Events")
        lines.append("")
        for stage, events in by_stage.items():
            lines.append(f"### {stage}")
            lines.append("")
            for ev in events:
                icon = {"INFO": "ℹ️", "WARN": "⚠️", "ERROR": "❌"}.get(ev.level, "•")
                row_tag = f" (row {ev.row_ref + 1})" if ev.row_ref is not None else ""
                lines.append(f"{icon} **{ev.level}**{row_tag}: {ev.message}")
                if ev.detail:
                    lines.append(f"   > {ev.detail}")
            lines.append("")

        return "\n".join(lines)
