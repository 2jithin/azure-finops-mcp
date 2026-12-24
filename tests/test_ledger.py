from decimal import Decimal

import pytest

from azure_finops_mcp.ledger import LedgerError, load_ledger, parse_ledger

HEADER = "row_id,period,service,resource_group,cost,currency\n"


def test_bundled_ledger_loads(ledger):
    assert len(ledger.rows) == 12
    assert ledger.periods == ("2026-03", "2026-04")
    assert len({row.row_id for row in ledger.rows}) == 12


def test_load_ledger_reads_an_operator_supplied_file(tmp_path):
    path = tmp_path / "ledger.csv"
    path.write_text(HEADER + "a1,2026-01,Storage,rg-a,1.50,EUR\n", encoding="utf-8")
    loaded = load_ledger(path)
    assert [row.currency for row in loaded.rows] == ["EUR"]


def test_negative_costs_are_allowed_because_credits_exist():
    loaded = parse_ledger(HEADER + "c1,2026-01,Storage,rg-a,-4.00,USD\n")
    assert loaded.rows[0].cost == Decimal("-4.00")


@pytest.mark.parametrize(
    ("csv_text", "message"),
    [
        ("row_id,period,service,resource_group,cost\na,2026-01,s,g,1.00\n", "missing required"),
        (HEADER + "a,2026-01,s,g,1.00,USD\na,2026-01,s,g,2.00,USD\n", "duplicate row_id"),
        (HEADER + "a,2026-13,s,g,1.00,USD\n", "not YYYY-MM"),
        (HEADER + "a,2026-3,s,g,1.00,USD\n", "not YYYY-MM"),
        (HEADER + "a,2026-01,s,g,NaN,USD\n", "plain decimal"),
        (HEADER + "a,2026-01,s,g,Infinity,USD\n", "plain decimal"),
        (HEADER + "a,2026-01,s,g,1e3,USD\n", "plain decimal"),
        (HEADER + 'a,2026-01,s,g,"1,000.00",USD\n', "plain decimal"),
        (HEADER + "a,2026-01,s,g,1.00,usd\n", "3-letter"),
        (HEADER + "a,2026-01,s,g,,USD\n", "empty value for cost"),
        (HEADER, "no data rows"),
    ],
)
def test_malformed_ledgers_are_rejected_with_the_line_number(csv_text, message):
    with pytest.raises(LedgerError, match=message):
        parse_ledger(csv_text)


def test_error_messages_name_the_offending_line():
    with pytest.raises(LedgerError, match="line 3"):
        parse_ledger(HEADER + "a,2026-01,s,g,1.00,USD\nb,2026-01,s,g,oops,USD\n")
