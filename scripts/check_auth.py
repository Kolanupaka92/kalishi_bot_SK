"""Step 1 test: confirm your DEMO API key works.

Usage:  python scripts/check_auth.py
Prints the exchange status and your demo cash balance.
"""

from __future__ import annotations

import asyncio
import sys

import httpx

from kbot.config import Environment, load_settings
from kbot.kalshi import KalshiAuthError, KalshiClient
from kbot.logging_setup import setup_logging


async def main() -> int:
    settings = load_settings()
    setup_logging(settings.log.level)
    env = settings.kalshi.trading_env
    print(f"Trading env: {env.value}   Market-data env: {settings.kalshi.market_data_env.value}")
    if env is not Environment.DEMO:
        print("Refusing: Phase 1 only checks DEMO credentials.")
        return 1

    try:
        client = KalshiClient.for_env(settings.kalshi, env, authenticated=True)
    except KalshiAuthError as exc:
        print(f"Setup problem: {exc}")
        return 1

    async with client:
        try:
            status = await client.get_exchange_status()
        except httpx.HTTPError as exc:
            print(f"Cannot reach Kalshi demo API: {exc}")
            return 1
        print(f"Exchange status: {status}")
        try:
            balance = await client.get_balance()
        except KalshiAuthError as exc:
            print(f"AUTH FAILED: {exc}")
            print("Check: key ID matches the key file, key was created on demo.kalshi.co, system clock is correct.")
            return 1
        print(f"OK - authenticated. Demo balance: ${balance:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
