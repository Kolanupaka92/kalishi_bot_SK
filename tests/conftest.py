import os

import pytest


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    """Keep tests independent of a developer's real .env and environment."""
    for key in list(os.environ):
        if key.startswith(("KALSHI_", "RISK_", "FEE_", "BOT_", "LOG_")):
            monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)
