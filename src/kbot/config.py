"""Configuration loaded from environment variables (and an optional .env file).

Design: every tunable lives here, grouped by concern. Secrets are only ever
read from the environment; nothing sensitive has a default value.
Risk limits are validated at startup so an inconsistent config fails fast
instead of silently trading with bad limits.
"""

from __future__ import annotations

from decimal import Decimal
from enum import Enum
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(str, Enum):
    DEMO = "demo"
    PROD = "prod"


class BotMode(str, Enum):
    PAPER = "paper"
    LIVE = "live"


# Kalshi recommends the external-api hosts for API traders; the older shared
# hosts (api.elections.kalshi.com / demo-api.kalshi.co) are still supported.
REST_BASE_URLS: dict[Environment, str] = {
    Environment.DEMO: "https://external-api.demo.kalshi.co/trade-api/v2",
    Environment.PROD: "https://external-api.kalshi.com/trade-api/v2",
}
WS_URLS: dict[Environment, str] = {
    Environment.DEMO: "wss://demo-api.kalshi.co/trade-api/ws/v2",
    Environment.PROD: "wss://api.elections.kalshi.com/trade-api/ws/v2",
}

_COMMON = dict(env_file=".env", env_file_encoding="utf-8", extra="ignore")


class KalshiSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KALSHI_", **_COMMON)

    trading_env: Environment = Environment.DEMO
    market_data_env: Environment = Environment.PROD
    series_ticker: str = "KXBTC15M"

    demo_api_key_id: str | None = None
    demo_private_key_path: Path | None = None
    prod_api_key_id: str | None = None
    prod_private_key_path: Path | None = None

    # Optional overrides (e.g. to point at the shared hosts)
    demo_rest_url: str | None = None
    prod_rest_url: str | None = None

    def rest_url(self, env: Environment) -> str:
        override = self.demo_rest_url if env is Environment.DEMO else self.prod_rest_url
        return override or REST_BASE_URLS[env]

    def credentials(self, env: Environment) -> tuple[str | None, Path | None]:
        if env is Environment.DEMO:
            return self.demo_api_key_id or None, self.demo_private_key_path
        return self.prod_api_key_id or None, self.prod_private_key_path


class RiskSettings(BaseSettings):
    """Hard risk limits in USD. All are enforced by the risk manager."""

    model_config = SettingsConfigDict(env_prefix="RISK_", **_COMMON)

    starting_capital: Decimal = Decimal("100")
    max_risk_per_market: Decimal = Decimal("4")
    max_total_at_risk: Decimal = Decimal("18")
    daily_loss_limit: Decimal = Decimal("18")
    kill_switch_loss: Decimal = Decimal("45")
    min_position_usd: Decimal = Decimal("2")
    target_position_usd: Decimal = Decimal("4")
    count_unrealized_in_daily_loss: bool = True
    daily_reset_tz: str = "America/Chicago"

    @field_validator(
        "starting_capital",
        "max_risk_per_market",
        "max_total_at_risk",
        "daily_loss_limit",
        "kill_switch_loss",
        "min_position_usd",
        "target_position_usd",
    )
    @classmethod
    def _positive(cls, v: Decimal) -> Decimal:
        if v <= 0:
            raise ValueError("risk values must be positive")
        return v

    @field_validator("daily_reset_tz")
    @classmethod
    def _valid_tz(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown time zone: {v}") from exc
        return v

    @model_validator(mode="after")
    def _consistent(self) -> "RiskSettings":
        if self.max_risk_per_market > self.max_total_at_risk:
            raise ValueError("max_risk_per_market cannot exceed max_total_at_risk")
        if self.min_position_usd > self.target_position_usd:
            raise ValueError("min_position_usd cannot exceed target_position_usd")
        if self.target_position_usd > self.max_risk_per_market:
            raise ValueError("target_position_usd cannot exceed max_risk_per_market")
        if self.daily_loss_limit > self.kill_switch_loss:
            raise ValueError("daily_loss_limit cannot exceed kill_switch_loss")
        if self.kill_switch_loss > self.starting_capital:
            raise ValueError("kill_switch_loss cannot exceed starting_capital")
        return self

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.daily_reset_tz)


class FeeSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FEE_", **_COMMON)

    taker_rate: Decimal = Decimal("0.07")
    maker_rate: Decimal = Decimal("0.0175")
    maker_fees_apply: bool = True  # conservative default


class BotSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BOT_", **_COMMON)

    mode: BotMode = BotMode.PAPER


class LogSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LOG_", **_COMMON)

    level: str = "INFO"


class Settings(BaseModel):
    kalshi: KalshiSettings = Field(default_factory=KalshiSettings)
    risk: RiskSettings = Field(default_factory=RiskSettings)
    fees: FeeSettings = Field(default_factory=FeeSettings)
    bot: BotSettings = Field(default_factory=BotSettings)
    log: LogSettings = Field(default_factory=LogSettings)

    @model_validator(mode="after")
    def _phase1_safety(self) -> "Settings":
        # Phase 1 guard: live mode and production trading are not allowed yet.
        if self.bot.mode is BotMode.LIVE:
            raise ValueError("BOT_MODE=live is disabled in Phase 1; use paper")
        if self.kalshi.trading_env is Environment.PROD:
            raise ValueError("KALSHI_TRADING_ENV=prod is disabled in Phase 1; use demo")
        return self


def load_settings() -> Settings:
    return Settings()
