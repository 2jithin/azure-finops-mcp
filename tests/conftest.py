import pytest

from azure_finops_mcp.ledger import Ledger, load_ledger


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(scope="session")
def ledger() -> Ledger:
    return load_ledger()
