"""Result models. Their JSON schemas are published to MCP clients as each tool's output schema."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

GroupBy = Literal["service", "resource_group"]


class PeriodTotal(BaseModel):
    period: str
    total: Decimal = Field(description="Exact sum of the rows listed in row_ids.")
    row_ids: list[str] = Field(description="Ledger rows that were summed (the evidence).")


class SpendComparison(BaseModel):
    currency: str
    baseline: PeriodTotal
    comparison: PeriodTotal
    change: Decimal = Field(description="comparison.total minus baseline.total.")
    change_pct: Decimal | None = Field(
        description="Change as a percentage of the baseline, one decimal place. "
        "Null when the baseline total is zero."
    )


class Driver(BaseModel):
    group: str
    baseline: Decimal
    comparison: Decimal
    change: Decimal
    change_pct: Decimal | None = Field(
        description="Change as a percentage of this group's baseline. Null when that is zero."
    )
    share_of_total_change_pct: Decimal | None = Field(
        description="This group's change as a percentage of the total change. It can exceed "
        "100 or be negative when other groups move the opposite way. "
        "Null when the total change is zero."
    )
    baseline_row_ids: list[str]
    comparison_row_ids: list[str]


class CostDrivers(BaseModel):
    currency: str
    group_by: GroupBy
    baseline_period: str
    comparison_period: str
    total_change: Decimal
    drivers: list[Driver] = Field(description="Largest absolute changes first.")
    others_change: Decimal = Field(
        description="Combined change of the groups not listed, so that "
        "sum(drivers.change) + others_change == total_change."
    )
