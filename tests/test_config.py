from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from kbot.config import Environment, RiskSettings, load_settings


def test_defaults_match_hard_limits():
    s = load_settings()
    r = s.risk
    assert (r.max_risk_per_market, r.max_total_at_risk, r.daily_loss_limit, r.kill_switch_loss) == (
        D(4), D(18), D(18), D(45)
    )
    assert s.kalshi.trading_env is Environment.DEMO
    assert s.kalshi.market_data_env is Environment.PROD
    assert r.daily_reset_tz == "America/Chicago"


def test_env_overrides(monkeypatch):
    monkeypatch.setenv("RISK_MAX_RISK_PER_MARKET", "3")
    monkeypatch.setenv("RISK_TARGET_POSITION_USD", "3")
    assert load_settings().risk.max_risk_per_market == D(3)


def test_inconsistent_limits_rejected():
    with pytest.raises(ValidationError):
        RiskSettings(max_risk_per_market=D(20))  # > total at risk
    with pytest.raises(ValidationError):
        RiskSettings(target_position_usd=D(6))  # > per-market cap
    with pytest.raises(ValidationError):
        RiskSettings(daily_reset_tz="Mars/Olympus")


@pytest.mark.parametrize("var,value", [("BOT_MODE", "live"), ("KALSHI_TRADING_ENV", "prod")])
def test_phase1_blocks_live_and_prod_trading(monkeypatch, var, value):
    monkeypatch.setenv(var, value)
    with pytest.raises(ValidationError):
        load_settings()
