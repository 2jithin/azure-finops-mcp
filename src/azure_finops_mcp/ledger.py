"""Ledger loading and validation.

The ledger is a plain CSV. Every row carries a unique ``row_id`` so that any number returned by
a tool can be traced back to the rows it was computed from.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass
from decimal import Decimal
from importlib import resources
from pathlib import Path

REQUIRED_COLUMNS = ("row_id", "period", "service", "resource_group", "cost", "currency")

PERIOD_PATTERN = r"^\d{4}-(0[1-9]|1[0-2])$"
_PERIOD = re.compile(PERIOD_PATTERN)
_CURRENCY = re.compile(r"^[A-Z]{3}$")
# Plain decimals only: this rejects NaN, Infinity, exponents and thousands separators.
_AMOUNT = re.compile(r"^-?\d+(\.\d+)?$")


class LedgerError(ValueError):
    """The ledger file is malformed."""


@dataclass(frozen=True, slots=True)
class LedgerRow:
    row_id: str
    period: str
    service: str
    resource_group: str
    cost: Decimal
    currency: str


@dataclass(frozen=True, slots=True)
class Ledger:
    rows: tuple[LedgerRow, ...]

    @property
    def periods(self) -> tuple[str, ...]:
        return tuple(sorted({row.period for row in self.rows}))

    def for_period(self, period: str) -> tuple[LedgerRow, ...]:
        return tuple(row for row in self.rows if row.period == period)


def load_ledger(path: Path | None = None) -> Ledger:
    """Load ``path``, or the bundled synthetic ledger when no path is given."""
    if path is None:
        resource = resources.files("azure_finops_mcp").joinpath("data/synthetic_ledger.csv")
        return parse_ledger(resource.read_text(encoding="utf-8"))
    return parse_ledger(Path(path).read_text(encoding="utf-8"))


def parse_ledger(text: str) -> Ledger:
    reader = csv.DictReader(io.StringIO(text, newline=""))
    missing = [name for name in REQUIRED_COLUMNS if name not in (reader.fieldnames or [])]
    if missing:
        raise LedgerError(f"missing required column(s): {', '.join(missing)}")

    rows: list[LedgerRow] = []
    seen: set[str] = set()
    for record in reader:
        line = reader.line_num
        values = {name: (record.get(name) or "").strip() for name in REQUIRED_COLUMNS}
        empty = [name for name, value in values.items() if not value]
        if empty:
            raise LedgerError(f"line {line}: empty value for {', '.join(empty)}")
        if values["row_id"] in seen:
            raise LedgerError(f"line {line}: duplicate row_id {values['row_id']!r}")
        if not _PERIOD.match(values["period"]):
            raise LedgerError(f"line {line}: period {values['period']!r} is not YYYY-MM")
        if not _CURRENCY.match(values["currency"]):
            raise LedgerError(
                f"line {line}: currency {values['currency']!r} is not a 3-letter code"
            )
        if not _AMOUNT.match(values["cost"]):
            raise LedgerError(f"line {line}: cost {values['cost']!r} is not a plain decimal")
        seen.add(values["row_id"])
        rows.append(
            LedgerRow(
                row_id=values["row_id"],
                period=values["period"],
                service=values["service"],
                resource_group=values["resource_group"],
                cost=Decimal(values["cost"]),
                currency=values["currency"],
            )
        )

    if not rows:
        raise LedgerError("the ledger has a header but no data rows")
    return Ledger(rows=tuple(rows))
