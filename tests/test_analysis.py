import csv
from decimal import Decimal
from pathlib import Path

import pytest

from azure_finops_mcp.analysis import AnalysisError, compare_spend, top_cost_drivers
from azure_finops_mcp.ledger import parse_ledger

HEADER = "row_id,period,service,resource_group,cost,currency\n"
BUNDLED_CSV = Path(__file__).parents[1] / "src/azure_finops_mcp/data/synthetic_ledger.csv"


def oracle_total(period: str) -> Decimal:
    """Independent recomputation straight from the CSV, without the project's own loader."""
    with BUNDLED_CSV.open(newline="", encoding="utf-8") as handle:
        return sum(
            (Decimal(row["cost"]) for row in csv.DictReader(handle) if row["period"] == period),
            Decimal("0"),
        )


def test_compare_spend_matches_an_independent_recomputation(ledger):
    result = compare_spend(ledger, "2026-03", "2026-04")

    assert result.baseline.total == oracle_total("2026-03") == Decimal("100.00")
    assert result.comparison.total == oracle_total("2026-04") == Decimal("145.00")
    assert result.currency == "USD"
    assert result.change == Decimal("45.00")
    assert result.change_pct == Decimal("45.0")
    assert result.baseline.row_ids == ["r001", "r002", "r003", "r004", "r005", "r006"]
    assert result.comparison.row_ids == ["r101", "r102", "r103", "r104", "r105", "r106"]


def test_the_top_service_driver_is_openai_with_its_evidence(ledger):
    result = top_cost_drivers(ledger, "2026-03", "2026-04", group_by="service", limit=3)

    top = result.drivers[0]
    assert top.group == "Azure OpenAI"
    assert (top.baseline, top.comparison, top.change) == (
        Decimal("40.00"),
        Decimal("80.00"),
        Decimal("40.00"),
    )
    assert top.change_pct == Decimal("100.0")
    assert top.share_of_total_change_pct == Decimal("88.9")
    assert top.baseline_row_ids == ["r001", "r002"]
    assert top.comparison_row_ids == ["r101", "r102"]
    assert [driver.group for driver in result.drivers] == [
        "Azure OpenAI",
        "Log Analytics",
        "Azure Kubernetes Service",
    ]


def test_ties_are_ordered_by_group_name(ledger):
    result = top_cost_drivers(ledger, "2026-03", "2026-04", group_by="service", limit=5)
    assert [driver.group for driver in result.drivers[-2:]] == ["Azure AI Search", "Storage"]


def test_a_large_decrease_outranks_a_small_increase():
    ledger = parse_ledger(
        HEADER
        + "a1,2026-01,Falling,rg-a,100.00,USD\n"
        + "b1,2026-01,Rising,rg-a,10.00,USD\n"
        + "c1,2026-01,Steady,rg-a,5.00,USD\n"
        + "a2,2026-02,Falling,rg-a,10.00,USD\n"
        + "b2,2026-02,Rising,rg-a,20.00,USD\n"
        + "c2,2026-02,Steady,rg-a,6.00,USD\n"
    )
    result = top_cost_drivers(ledger, "2026-01", "2026-02")
    assert [(driver.group, driver.change) for driver in result.drivers] == [
        ("Falling", Decimal("-90.00")),
        ("Rising", Decimal("10.00")),
        ("Steady", Decimal("1.00")),
    ]


@pytest.mark.parametrize("group_by", ["service", "resource_group"])
@pytest.mark.parametrize("limit", [1, 2, 3, 4, 5])
def test_listed_drivers_plus_others_always_reconcile_to_the_total_change(ledger, group_by, limit):
    result = top_cost_drivers(ledger, "2026-03", "2026-04", group_by=group_by, limit=limit)

    listed = sum((driver.change for driver in result.drivers), Decimal("0"))
    assert listed + result.others_change == result.total_change == Decimal("45.00")


def test_breakdown_by_resource_group(ledger):
    result = top_cost_drivers(ledger, "2026-03", "2026-04", group_by="resource_group", limit=4)
    changes = {driver.group: driver.change for driver in result.drivers}
    assert changes == {
        "rg-mycompany-ai-inference": Decimal("30.50"),
        "rg-mycompany-ai-batch": Decimal("10.00"),
        "rg-mycompany-platform": Decimal("4.00"),
        "rg-mycompany-data": Decimal("0.50"),
    }
    assert result.drivers[0].share_of_total_change_pct == Decimal("67.8")


def test_an_unknown_period_is_an_error_not_zero_spend(ledger):
    with pytest.raises(AnalysisError) as raised:
        compare_spend(ledger, "2026-03", "2026-05")
    assert "2026-05" in str(raised.value)
    assert "available periods: 2026-03, 2026-04" in str(raised.value)


def test_a_group_with_no_rows_in_an_existing_period_is_real_zero_spend():
    ledger = parse_ledger(
        HEADER
        + "a,2026-01,Storage,rg-a,10.00,USD\n"
        + "b,2026-01,Search,rg-a,5.00,USD\n"
        + "c,2026-02,Storage,rg-a,10.00,USD\n"
    )
    result = top_cost_drivers(ledger, "2026-01", "2026-02")
    dropped = next(driver for driver in result.drivers if driver.group == "Search")
    assert dropped.comparison == Decimal("0.00")
    assert dropped.change == Decimal("-5.00")
    assert dropped.comparison_row_ids == []


def test_a_zero_baseline_gives_no_percentage_instead_of_dividing_by_zero():
    ledger = parse_ledger(
        HEADER + "a,2026-01,Storage,rg-a,0.00,USD\n" + "b,2026-02,Storage,rg-a,5.00,USD\n"
    )
    assert compare_spend(ledger, "2026-01", "2026-02").change_pct is None
    assert top_cost_drivers(ledger, "2026-01", "2026-02").drivers[0].change_pct is None


def test_no_total_change_gives_no_share():
    ledger = parse_ledger(
        HEADER + "a,2026-01,Storage,rg-a,5.00,USD\n" + "b,2026-02,Storage,rg-a,5.00,USD\n"
    )
    driver = top_cost_drivers(ledger, "2026-01", "2026-02").drivers[0]
    assert driver.share_of_total_change_pct is None


def test_a_share_can_exceed_one_hundred_when_other_groups_fall():
    ledger = parse_ledger(
        HEADER
        + "a1,2026-01,Up,rg-a,100.00,USD\n"
        + "b1,2026-01,Down,rg-a,50.00,USD\n"
        + "a2,2026-02,Up,rg-a,150.00,USD\n"
        + "b2,2026-02,Down,rg-a,40.00,USD\n"
    )
    shares = {
        driver.group: driver.share_of_total_change_pct
        for driver in top_cost_drivers(ledger, "2026-01", "2026-02").drivers
    }
    assert shares == {"Up": Decimal("125.0"), "Down": Decimal("-25.0")}


def test_mixed_currencies_are_refused():
    ledger = parse_ledger(
        HEADER + "a,2026-01,Storage,rg-a,10.00,USD\n" + "b,2026-02,Storage,rg-a,10.00,EUR\n"
    )
    for call in (compare_spend, top_cost_drivers):
        with pytest.raises(AnalysisError, match="mix currencies"):
            call(ledger, "2026-01", "2026-02")


def test_a_foreign_currency_in_an_unrelated_period_does_not_matter():
    ledger = parse_ledger(
        HEADER
        + "a,2026-01,Storage,rg-a,10.00,USD\n"
        + "b,2026-02,Storage,rg-a,12.00,USD\n"
        + "c,2026-03,Storage,rg-a,99.00,EUR\n"
    )
    assert compare_spend(ledger, "2026-01", "2026-02").currency == "USD"


def test_amounts_are_exact_decimals_not_floats():
    ledger = parse_ledger(
        HEADER
        + "a,2026-01,Storage,rg-a,0.10,USD\n"
        + "b,2026-01,Storage,rg-b,0.20,USD\n"
        + "c,2026-02,Storage,rg-a,0.30,USD\n"
    )
    result = compare_spend(ledger, "2026-01", "2026-02")
    assert result.baseline.total == Decimal("0.30")
    assert result.change == Decimal("0.00")
    assert str(result.baseline.total) == "0.30"


def test_a_tiny_negative_change_is_not_reported_as_negative_zero():
    ledger = parse_ledger(
        HEADER + "a,2026-01,Storage,rg-a,100000.00,USD\n" + "b,2026-02,Storage,rg-a,99999.99,USD\n"
    )
    assert str(compare_spend(ledger, "2026-01", "2026-02").change_pct) == "0.0"


@pytest.mark.parametrize("period", ["April", "2026-4", "2026-13", "", "2026-04-01"])
def test_malformed_periods_are_rejected(ledger, period):
    with pytest.raises(AnalysisError, match="YYYY-MM"):
        compare_spend(ledger, period, "2026-04")


@pytest.mark.parametrize("limit", [0, -1, 21])
def test_limit_must_be_in_range(ledger, limit):
    with pytest.raises(AnalysisError, match="limit"):
        top_cost_drivers(ledger, "2026-03", "2026-04", limit=limit)


def test_unknown_grouping_is_rejected(ledger):
    with pytest.raises(AnalysisError, match="group_by"):
        top_cost_drivers(ledger, "2026-03", "2026-04", group_by="region")  # type: ignore[arg-type]
