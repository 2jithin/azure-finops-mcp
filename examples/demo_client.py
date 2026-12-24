"""Drive the server the way an MCP host does: spawn it over stdio, list its tools, call them.

Run with ``uv run python examples/demo_client.py``. Server logs go to stderr; this script's
stdout is the transcript that is committed in docs/demo-transcript.txt.
"""

from __future__ import annotations

import sys
from decimal import Decimal
from typing import Any

import anyio
from mcp import Client, StdioServerParameters

SERVER = StdioServerParameters(command=sys.executable, args=["-m", "azure_finops_mcp"])


def signed(value: str, places: int = 2) -> str:
    return format(Decimal(value), f"+.{places}f")


def percent(value: str | None) -> str:
    return "n/a" if value is None else f"{signed(value, 1)}%"


def rows(ids: list[str]) -> str:
    return " ".join(ids) if ids else "-"


def print_comparison(data: dict[str, Any]) -> None:
    currency = data["currency"]
    for side in ("baseline", "comparison"):
        part = data[side]
        print(f"  {part['period']}  {part['total']:>7} {currency}  rows {rows(part['row_ids'])}")
    print(f"  change   {signed(data['change']):>7} {currency}  ({percent(data['change_pct'])})")


DRIVER_HEADER = (
    f"     {'group':<26} {'before':>7} {'after':>7} {'change':>8} {'change%':>8} {'share':>7}"
    "  evidence rows"
)


def driver_line(rank: int, driver: dict[str, Any]) -> str:
    share_value = driver["share_of_total_change_pct"]
    share = "n/a" if share_value is None else f"{share_value}%"
    evidence = f"{rows(driver['baseline_row_ids'])} -> {rows(driver['comparison_row_ids'])}"
    return (
        f"  {rank}. {driver['group']:<26} {driver['baseline']:>7} {driver['comparison']:>7} "
        f"{signed(driver['change']):>8} {percent(driver['change_pct']):>8} {share:>7}  {evidence}"
    )


def print_drivers(data: dict[str, Any]) -> None:
    print(DRIVER_HEADER)
    for rank, driver in enumerate(data["drivers"], start=1):
        print(driver_line(rank, driver))
    print(f"  others {signed(data['others_change'])}")
    listed = sum((Decimal(driver["change"]) for driver in data["drivers"]), Decimal("0"))
    reconciled = listed + Decimal(data["others_change"]) == Decimal(data["total_change"])
    print(f"  drivers + others == total change ({signed(data['total_change'])}): {reconciled}")


async def main() -> None:
    print("azure-finops-mcp over stdio")
    async with Client(SERVER) as client:
        print("\ntools/list")
        for tool in (await client.list_tools()).tools:
            read_only = tool.annotations.read_only_hint if tool.annotations else None
            print(f"  {tool.name:<17} read-only={read_only}")

        print("\ncompare_spend 2026-03 -> 2026-04")
        result = await client.call_tool(
            "compare_spend", {"baseline_period": "2026-03", "comparison_period": "2026-04"}
        )
        data: dict[str, Any] = result.structured_content or {}
        print_comparison(data)

        for group_by, limit in (("service", 3), ("resource_group", 2)):
            print(f"\ntop_cost_drivers group_by={group_by} limit={limit}")
            result = await client.call_tool(
                "top_cost_drivers",
                {
                    "baseline_period": "2026-03",
                    "comparison_period": "2026-04",
                    "group_by": group_by,
                    "limit": limit,
                },
            )
            data = result.structured_content or {}
            print_drivers(data)

        print("\ncompare_spend 2026-03 -> 2026-05 (a period that has no rows)")
        result = await client.call_tool(
            "compare_spend", {"baseline_period": "2026-03", "comparison_period": "2026-05"}
        )
        print(f"  is_error={result.is_error}")
        print(f"  {result.content[0].text}")  # type: ignore[union-attr]


if __name__ == "__main__":
    anyio.run(main)
