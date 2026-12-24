# azure-finops-mcp

A **read-only [Model Context Protocol](https://modelcontextprotocol.io) server** that lets an AI agent answer cloud-cost questions without doing arithmetic itself. Every total is computed in code with exact `Decimal` math and returned together with the ledger row IDs it came from, so any number can be traced and checked.

## See it work

**What drove the extra $45?** Azure OpenAI accounts for $40 (88.9%). The tool cites four rows: `r001`, `r002`, `r101` and `r102`. [Check the ledger](src/azure_finops_mcp/data/synthetic_ledger.csv) or run `uv run --locked python examples/demo_client.py` with Python 3.11+ and uv.

```text
azure-finops-mcp over stdio

tools/list
  compare_spend     read-only=True
  top_cost_drivers  read-only=True

compare_spend 2026-03 -> 2026-04
  2026-03   100.00 USD  rows r001 r002 r003 r004 r005 r006
  2026-04   145.00 USD  rows r101 r102 r103 r104 r105 r106
  change    +45.00 USD  (+45.0%)

top_cost_drivers group_by=service limit=3
     group                       before   after   change  change%   share  evidence rows
  1. Azure OpenAI                 40.00   80.00   +40.00  +100.0%   88.9%  r001 r002 -> r101 r102
  2. Log Analytics                 8.00   11.00    +3.00   +37.5%    6.7%  r006 -> r106
  3. Azure Kubernetes Service     30.00   31.00    +1.00    +3.3%    2.2%  r003 -> r103
  others +1.00
  drivers + others == total change (+45.00): True

top_cost_drivers group_by=resource_group limit=2
     group                       before   after   change  change%   share  evidence rows
  1. rg-mycompany-ai-inference    37.00   67.50   +30.50   +82.4%   67.8%  r001 r004 -> r101 r104
  2. rg-mycompany-ai-batch        15.00   25.00   +10.00   +66.7%   22.2%  r002 -> r102
  others +4.50
  drivers + others == total change (+45.00): True

compare_spend 2026-03 -> 2026-05 (a period that has no rows)
  is_error=True
  Error executing tool compare_spend: no ledger rows for period '2026-05'; available periods: 2026-03, 2026-04
```

The script starts the server as a subprocess and talks to it over stdio, the way an MCP host does. A test fails if the demo output or this README drifts from [the transcript](docs/demo-transcript.txt).

## Why this exists

Language models are unreliable at summing a column of numbers, and they will confidently answer questions about data they have never seen. A better prompt does not fix that. A tool does:

1. **The arithmetic happens in code** (`decimal.Decimal`, no floats), not in the model.
2. **Every result carries its evidence**: the ledger row IDs that were summed, so a person or a second check can verify any figure.
3. **Unanswerable questions fail loudly.** An unknown period or mixed currencies is an error, not a guess. Without that, a model would report a missing month as "spend fell 100%".
4. **It cannot change anything and cannot read arbitrary files.** The tools are read-only, and the ledger path is chosen by the operator, never by the model.

## How it fits together

```mermaid
flowchart LR
    host["MCP host or agent loop"] -->|"stdio, JSON-RPC"| server["azure-finops-mcp<br/>read-only tools"]
    server --> analysis["analysis.py<br/>exact Decimal arithmetic"]
    analysis --> ledger["ledger.py<br/>strict CSV validation"]
    ledger --> csv[("synthetic_ledger.csv")]
```

## Tools

| Tool | Inputs | Returns |
|---|---|---|
| `compare_spend` | `baseline_period`, `comparison_period` (`YYYY-MM`) | Both totals, the change, the percentage change and the row IDs that were summed. |
| `top_cost_drivers` | The same two periods, plus `group_by` (`service` or `resource_group`, default `service`) and `limit` (1 to 20, default 5) | Groups ranked by absolute change, each with its share of the total change and its evidence row IDs. `others_change` covers the groups not listed, so the listed drivers always add up to the total. |

Both tools are annotated read-only and idempotent. Amounts are JSON strings (for example `"45.00"`) so no binary-float rounding is introduced on the wire; parse them with `Decimal`. Failures come back as MCP tool errors (`is_error`) with messages a model can act on.

## Run it

Requires Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```bash
uv sync                                  # install
uv run pytest                            # tests
uv run python examples/demo_client.py    # the transcript above
```

Serve it to an MCP host over stdio:

```bash
uv run azure-finops-mcp                  # bundled synthetic ledger
uv run azure-finops-mcp --ledger my.csv  # your own ledger
```

A host that launches stdio servers from a JSON config needs an entry of this shape:

```json
{
  "mcpServers": {
    "finops": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/azure-finops-mcp", "azure-finops-mcp"]
    }
  }
}
```

I verified the server with this repository's own MCP client and test suite. I have not tested it inside a specific host application.

### Ledger format

```csv
row_id,period,service,resource_group,cost,currency
r001,2026-03,Azure OpenAI,rg-mycompany-ai-inference,25.00,USD
```

`row_id` must be unique, `period` is `YYYY-MM`, `cost` is a plain decimal (negative values are allowed for credits) and `currency` is three capital letters. Malformed files are rejected at start-up with the line number. NaN, Infinity, exponents and thousands separators are rejected.

## What the tests prove

- The headline numbers match an **independent recomputation** read straight from the CSV, without the project's own loader.
- For every `limit` and both `group_by` values, listed drivers plus `others_change` equal the total change.
- Edge cases: an unknown period versus genuine zero spend, a zero baseline (no percentage instead of a division error), shares above 100%, `-0.0` normalisation, mixed currencies, and duplicate or non-finite ledger values.
- The same results come back through the in-memory transport and through a **real stdio subprocess**, and an unreadable ledger stops the server with a message on stderr and nothing on stdout.

## Design decisions

- **Two tools, not twenty.** Each answers one question, which leaves a model fewer ways to pick the wrong one.
- **Errors instead of zeros.** A period with no rows is unknown, which is not the same as zero spend. The error lists the periods that exist.
- **Exact arithmetic.** Sums use `Decimal` and are not rounded. Only percentages are rounded, to one decimal place.
- **Deterministic ranking.** Drivers are ordered by absolute change, with the group name as the tie-breaker.
- **The operator picks the data.** `--ledger` is a command-line flag. No tool accepts a path.

## Limitations

- Synthetic data with two monthly periods. There is no Azure Cost Management integration, no API calls and no authentication.
- stdio only. That suits a local process behind a host; there is no HTTP deployment, auth or multi-tenant isolation.
- One currency per query and no FX conversion.
- Row IDs are returned in full. A real ledger with many rows would need pagination.
- Monthly periods only.

## Troubleshooting

- **`uv: command not found`**: install [uv](https://docs.astral.sh/uv/).
- **The server prints nothing when started by hand**: expected. stdout is the protocol channel and logs go to stderr.
- **`cannot load the ledger`**: the message names the line and the rule that failed.
- **Python older than 3.11**: the `mcp` 2.x SDK requires 3.11 or newer.

## Layout

```text
src/azure_finops_mcp/
  ledger.py       strict CSV loading and validation
  analysis.py     exact Decimal analysis (compare_spend, top_cost_drivers)
  models.py       result models, published as the tools' output schemas
  server.py       MCP tool registration (read-only annotations)
  __main__.py     stdio entry point
  data/           synthetic_ledger.csv
examples/demo_client.py   stdio client that prints the transcript
docs/demo-transcript.txt  committed transcript, checked by a test
tests/                    unit tests, in-memory MCP tests, real stdio tests
```

## License

MIT. See [LICENSE](LICENSE).
