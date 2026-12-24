"""Command line entry point: serves the ledger over MCP stdio."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from .ledger import LedgerError, load_ledger
from .server import create_server


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="azure-finops-mcp",
        description="Serve a cost ledger to MCP clients over stdio (read-only).",
    )
    parser.add_argument(
        "--ledger",
        type=Path,
        help="CSV ledger to serve instead of the bundled synthetic one",
    )
    args = parser.parse_args(argv)
    try:
        ledger = load_ledger(args.ledger)
    except (OSError, LedgerError) as error:
        # stdout carries the protocol, so diagnostics go to stderr.
        parser.exit(2, f"azure-finops-mcp: cannot load the ledger: {error}\n")
    create_server(ledger).run()


if __name__ == "__main__":
    main()
