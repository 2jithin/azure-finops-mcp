"""MCP server: exposes the analysis functions as read-only tools."""

from __future__ import annotations

from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from . import analysis
from .ledger import PERIOD_PATTERN, Ledger, load_ledger
from .models import CostDrivers, GroupBy, SpendComparison

INSTRUCTIONS = (
    "Answers cloud-cost questions from a spend ledger. Use compare_spend for totals and "
    "top_cost_drivers to explain what changed. Quote amounts exactly as returned, cite the "
    "row_ids as evidence, and never add or divide amounts yourself. If a period is unknown "
    "the error lists the periods that exist."
)

_READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

Period = Annotated[
    str,
    Field(pattern=PERIOD_PATTERN, description="Billing period as YYYY-MM, for example 2026-03."),
]


def create_server(ledger: Ledger | None = None) -> MCPServer:
    """Build the server. The model never chooses a file: the operator picks the ledger."""
    ledger = ledger if ledger is not None else load_ledger()
    mcp = MCPServer("azure-finops-mcp", instructions=INSTRUCTIONS)

    @mcp.tool(annotations=_READ_ONLY)
    def compare_spend(baseline_period: Period, comparison_period: Period) -> SpendComparison:
        """Compare total spend between two billing periods.

        Returns both totals, the change and the row_ids that were summed.
        """
        try:
            return analysis.compare_spend(ledger, baseline_period, comparison_period)
        except analysis.AnalysisError as error:
            raise ToolError(str(error)) from error

    @mcp.tool(annotations=_READ_ONLY)
    def top_cost_drivers(
        baseline_period: Period,
        comparison_period: Period,
        group_by: Annotated[
            GroupBy, Field(description="Dimension to break the change down by.")
        ] = "service",
        limit: Annotated[
            int, Field(ge=1, le=analysis.MAX_LIMIT, description="How many drivers to return.")
        ] = 5,
    ) -> CostDrivers:
        """Explain a change in spend by ranking groups by absolute change.

        Each driver carries its share of the total change and the evidence row_ids.
        """
        try:
            return analysis.top_cost_drivers(
                ledger, baseline_period, comparison_period, group_by=group_by, limit=limit
            )
        except analysis.AnalysisError as error:
            raise ToolError(str(error)) from error

    return mcp
