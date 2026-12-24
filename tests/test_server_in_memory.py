import pytest
from mcp import Client

from azure_finops_mcp.server import create_server

pytestmark = pytest.mark.anyio


async def test_both_tools_are_published_as_read_only_with_schemas():
    async with Client(create_server()) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}

    assert set(tools) == {"compare_spend", "top_cost_drivers"}
    for tool in tools.values():
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False
        assert tool.output_schema is not None
    period = tools["compare_spend"].input_schema["properties"]["baseline_period"]
    assert period["pattern"] == r"^\d{4}-(0[1-9]|1[0-2])$"


async def test_compare_spend_returns_exact_amounts_as_strings():
    async with Client(create_server()) as client:
        result = await client.call_tool(
            "compare_spend", {"baseline_period": "2026-03", "comparison_period": "2026-04"}
        )

    assert result.is_error is False
    assert result.structured_content is not None
    assert result.structured_content["baseline"]["total"] == "100.00"
    assert result.structured_content["comparison"]["total"] == "145.00"
    assert result.structured_content["change"] == "45.00"
    assert result.structured_content["change_pct"] == "45.0"


async def test_top_cost_drivers_returns_evidence_row_ids():
    async with Client(create_server()) as client:
        result = await client.call_tool(
            "top_cost_drivers",
            {
                "baseline_period": "2026-03",
                "comparison_period": "2026-04",
                "group_by": "service",
                "limit": 1,
            },
        )

    assert result.structured_content is not None
    driver = result.structured_content["drivers"][0]
    assert driver["group"] == "Azure OpenAI"
    assert driver["baseline_row_ids"] == ["r001", "r002"]
    assert driver["comparison_row_ids"] == ["r101", "r102"]
    assert result.structured_content["others_change"] == "5.00"


async def test_an_unknown_period_comes_back_as_a_tool_error_the_model_can_read():
    async with Client(create_server()) as client:
        result = await client.call_tool(
            "compare_spend", {"baseline_period": "2026-03", "comparison_period": "2026-05"}
        )

    assert result.is_error is True
    assert result.structured_content is None
    assert "available periods: 2026-03, 2026-04" in result.content[0].text


@pytest.mark.parametrize(
    "arguments",
    [
        {"baseline_period": "March", "comparison_period": "2026-04"},
        {"baseline_period": "2026-03", "comparison_period": "2026-04", "limit": 0},
        {"baseline_period": "2026-03", "comparison_period": "2026-04", "group_by": "region"},
    ],
)
async def test_invalid_arguments_are_rejected_before_the_analysis_runs(arguments):
    async with Client(create_server()) as client:
        result = await client.call_tool("top_cost_drivers", arguments)

    assert result.is_error is True
