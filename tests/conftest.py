import pytest

from tests.envelope import INSTANCE


@pytest.fixture(autouse=True)
def instance(monkeypatch):
    """Every writing command needs the instance URI (ADR-0033)."""
    monkeypatch.setenv("USKE_INSTANCE", INSTANCE)
