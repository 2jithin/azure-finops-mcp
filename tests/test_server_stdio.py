import subprocess
import sys

import pytest
from mcp import Client, StdioServerParameters

pytestmark = pytest.mark.anyio


def server_parameters(*extra: str) -> StdioServerParameters:
    return StdioServerParameters(command=sys.executable, args=["-m", "azure_finops_mcp", *extra])


async def test_a_real_subprocess_serves_the_tools_over_stdio():
    async with Client(server_parameters()) as client:
        tools = await client.list_tools()
        result = await client.call_tool(
            "compare_spend", {"baseline_period": "2026-03", "comparison_period": "2026-04"}
        )

    assert {tool.name for tool in tools.tools} == {"compare_spend", "top_cost_drivers"}
    assert result.is_error is False
    assert result.structured_content is not None
    assert result.structured_content["change"] == "45.00"


async def test_the_operator_can_serve_another_ledger_but_the_model_cannot_choose_a_file(tmp_path):
    ledger = tmp_path / "ledger.csv"
    ledger.write_text(
        "row_id,period,service,resource_group,cost,currency\n"
        "x1,2026-01,Storage,rg-x,10.00,EUR\n"
        "x2,2026-02,Storage,rg-x,12.50,EUR\n",
        encoding="utf-8",
    )

    async with Client(server_parameters("--ledger", str(ledger))) as client:
        tools = await client.list_tools()
        result = await client.call_tool(
            "compare_spend", {"baseline_period": "2026-01", "comparison_period": "2026-02"}
        )

    assert result.structured_content is not None
    assert result.structured_content["currency"] == "EUR"
    assert result.structured_content["change"] == "2.50"
    for tool in tools.tools:
        assert not {"path", "file", "ledger"} & set(tool.input_schema["properties"])


def test_an_unreadable_ledger_stops_the_server_with_a_message_on_stderr(tmp_path):
    completed = subprocess.run(
        [sys.executable, "-m", "azure_finops_mcp", "--ledger", str(tmp_path / "missing.csv")],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert completed.returncode == 2
    assert "cannot load the ledger" in completed.stderr
    assert completed.stdout == ""
