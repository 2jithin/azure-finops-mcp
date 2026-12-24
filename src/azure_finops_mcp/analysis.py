"""Spend analysis. All arithmetic is exact (``Decimal``); nothing here touches a float."""

from __future__ import annotations

import re
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal

from .ledger import PERIOD_PATTERN, Ledger, LedgerRow
from .models import CostDrivers, Driver, GroupBy, PeriodTotal, SpendComparison

MAX_LIMIT = 20
_PERIOD = re.compile(PERIOD_PATTERN)
_ONE_DECIMAL = Decimal("0.1")


class AnalysisError(ValueError):
    """The question cannot be answered correctly; the message explains why."""


def compare_spend(ledger: Ledger, baseline_period: str, comparison_period: str) -> SpendComparison:
    baseline_rows = _rows_for(ledger, baseline_period)
    comparison_rows = _rows_for(ledger, comparison_period)
    currency = _single_currency(baseline_rows + comparison_rows)

    baseline_total = _total(baseline_rows)
    comparison_total = _total(comparison_rows)
    change = comparison_total - baseline_total
    return SpendComparison(
        currency=currency,
        baseline=_period_total(baseline_period, baseline_total, baseline_rows),
        comparison=_period_total(comparison_period, comparison_total, comparison_rows),
        change=change,
        change_pct=_percent(change, baseline_total),
    )


def top_cost_drivers(
    ledger: Ledger,
    baseline_period: str,
    comparison_period: str,
    group_by: GroupBy = "service",
    limit: int = 5,
) -> CostDrivers:
    if group_by not in ("service", "resource_group"):
        raise AnalysisError(f"group_by must be 'service' or 'resource_group', got {group_by!r}")
    if not 1 <= limit <= MAX_LIMIT:
        raise AnalysisError(f"limit must be between 1 and {MAX_LIMIT}, got {limit}")

    baseline_rows = _rows_for(ledger, baseline_period)
    comparison_rows = _rows_for(ledger, comparison_period)
    currency = _single_currency(baseline_rows + comparison_rows)

    baseline_groups = _group(baseline_rows, group_by)
    comparison_groups = _group(comparison_rows, group_by)
    total_change = _total(comparison_rows) - _total(baseline_rows)

    drivers: list[Driver] = []
    for name in sorted(set(baseline_groups) | set(comparison_groups)):
        before = baseline_groups.get(name, [])
        after = comparison_groups.get(name, [])
        before_total, after_total = _total(before), _total(after)
        change = after_total - before_total
        drivers.append(
            Driver(
                group=name,
                baseline=before_total,
                comparison=after_total,
                change=change,
                change_pct=_percent(change, before_total),
                share_of_total_change_pct=_percent(change, total_change),
                baseline_row_ids=[row.row_id for row in before],
                comparison_row_ids=[row.row_id for row in after],
            )
        )

    # Largest absolute change first; the group name breaks ties so the order is deterministic.
    drivers.sort(key=lambda driver: (-abs(driver.change), driver.group))
    listed, rest = drivers[:limit], drivers[limit:]
    return CostDrivers(
        currency=currency,
        group_by=group_by,
        baseline_period=baseline_period,
        comparison_period=comparison_period,
        total_change=total_change,
        drivers=listed,
        others_change=sum((driver.change for driver in rest), Decimal("0.00")),
    )


def _rows_for(ledger: Ledger, period: str) -> tuple[LedgerRow, ...]:
    if not _PERIOD.match(period):
        raise AnalysisError(f"period {period!r} is not in YYYY-MM format")
    rows = ledger.for_period(period)
    if not rows:
        # A period with no rows is unknown, which is different from a period with zero spend.
        raise AnalysisError(
            f"no ledger rows for period {period!r}; available periods: {', '.join(ledger.periods)}"
        )
    return rows


def _single_currency(rows: Sequence[LedgerRow]) -> str:
    currencies = sorted({row.currency for row in rows})
    if len(currencies) != 1:
        raise AnalysisError(
            f"the selected rows mix currencies ({', '.join(currencies)}); "
            "refusing to add amounts in different currencies"
        )
    return currencies[0]


def _group(rows: Sequence[LedgerRow], group_by: GroupBy) -> dict[str, list[LedgerRow]]:
    groups: dict[str, list[LedgerRow]] = {}
    for row in rows:
        groups.setdefault(getattr(row, group_by), []).append(row)
    return groups


def _total(rows: Sequence[LedgerRow]) -> Decimal:
    return sum((row.cost for row in rows), Decimal("0.00"))


def _period_total(period: str, total: Decimal, rows: Sequence[LedgerRow]) -> PeriodTotal:
    return PeriodTotal(period=period, total=total, row_ids=[row.row_id for row in rows])


def _percent(part: Decimal, whole: Decimal) -> Decimal | None:
    if whole == 0:
        return None
    value = (part / whole * 100).quantize(_ONE_DECIMAL, rounding=ROUND_HALF_UP)
    # Rounding a tiny negative value would otherwise print as "-0.0".
    return value if value != 0 else Decimal("0.0")
