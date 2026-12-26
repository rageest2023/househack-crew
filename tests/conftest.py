from pathlib import Path

import pytest

from househack_crew.settings import load_buyer, load_market

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    """Tests must never read real keys or send real alerts."""
    import os

    for name in list(os.environ):
        if name.startswith(("LLM_", "WHATSAPP_", "SLACK_", "DASHBOARD_")) or name.endswith("_API_KEY"):
            monkeypatch.delenv(name)


@pytest.fixture
def buyer():
    return load_buyer(str(ROOT / "config" / "buyer.example.yaml"))[0]


@pytest.fixture
def market():
    return load_market("dc-md", ROOT)
