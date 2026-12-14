"""The export manifest - mandatory on every export.

`docs/export/export_standards.md` §5: "A manifest is what makes an
export reconcilable six months later. Without the filters and the row
count, a spreadsheet is an unverifiable assertion."

Every field the standard lists is REQUIRED here, and the dataclass has
no defaults for the ones that carry evidence. A manifest that silently
omitted `columns_omitted` would hide exactly the Q20 gap the owner
instructed must stay visible.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ExportManifest:
    t_code: str
    dataset: str
    filters: dict[str, Any]
    company_codes: tuple[str, ...]
    total_row_count: int
    part_count: int
    export_format: str
    format_reason: str
    currency_normalisation: str
    columns_omitted: tuple[dict[str, str], ...]
    exported_at_ist: str
    correlation_id: str
    source_system: str
    synthetic: bool
    part_index: int | None = None
    extraction_run: str | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)

    def rows(self) -> list[tuple[str, str]]:
        """Label/value pairs, in the order the standard lists them."""
        omitted = (
            "; ".join(
                f"{c.get('name', '?')} ({c.get('reason', 'no reason given')})"
                for c in self.columns_omitted
            )
            or "none"
        )
        part = (
            f"{self.part_index} of {self.part_count}"
            if self.part_index is not None
            else str(self.part_count)
        )
        out: list[tuple[str, str]] = [
            ("T-Code", self.t_code),
            ("Dataset", self.dataset),
            ("Company code(s)", ", ".join(self.company_codes) or "none"),
            ("Filters applied", _render_filters(self.filters)),
            ("Total row count", f"{self.total_row_count:,}"),
            ("Part count / this part", part),
            ("Format", self.export_format),
            ("Why this format", self.format_reason),
            ("Currency normalisation", self.currency_normalisation),
            ("Columns omitted", omitted),
            ("Exported at (IST)", self.exported_at_ist),
            ("Correlation ID", self.correlation_id),
            ("Source system", self.source_system),
            ("Extraction run", self.extraction_run or "not recorded"),
        ]
        if self.synthetic:
            # Owner instruction section 9: synthetic development records
            # must be clearly distinguished from real historical data.
            # In a file that outlives the screen, this is the only place
            # that distinction can survive.
            out.append((
                "DATA CLASSIFICATION",
                "SYNTHETIC DEVELOPMENT DATA - not real historical SAP records",
            ))
        out.extend(("Note", n) for n in self.notes)
        return out

    def as_text(self) -> str:
        width = max(len(label) for label, _ in self.rows())
        lines = [f"{label.ljust(width)} : {value}" for label, value in self.rows()]
        return "\n".join(lines) + "\n"


def _render_filters(filters: dict[str, Any]) -> str:
    """Filters verbatim, so the export can be reproduced.

    Empty values are dropped rather than rendered as `None`: a user
    reading `start_date: None` cannot tell an unset filter from a bug.
    """
    parts = [
        f"{k}={v}" for k, v in sorted(filters.items())
        if v is not None and v != ""
    ]
    return ", ".join(parts) or "none"
