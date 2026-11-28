"""Step 2 test: show the live KXBTC15M market and its order book.

Usage:
    python scripts/show_market.py            # one snapshot
    python scripts/show_market.py --watch 5  # refresh every 5 seconds (Ctrl+C to stop)

Reads market data from KALSHI_MARKET_DATA_ENV (default: prod, public read-only).
No orders are placed.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime, timezone
from decimal import Decimal

import httpx

from kbot.config import load_settings
from kbot.fees import order_fee
from kbot.kalshi import KalshiClient, Side
from kbot.logging_setup import setup_logging
from kbot.market.discovery import find_current_market


def _fmt(p: Decimal | None) -> str:
    return "  -- " if p is None else f"{p * 100:5.1f}¢"


async def snapshot(client: KalshiClient, series: str, settings) -> None:
    now = datetime.now(timezone.utc)
    market = await find_current_market(client, series, now)
    if market is None:
        print(f"[{now:%H:%M:%S}Z] No live {series} market right now (maintenance window or between rolls).")
        return
    book = await client.get_orderbook(market.ticker, depth=10)
    secs = market.seconds_to_close(now) or 0

    print("=" * 64)
    print(f"{market.ticker}   status={market.status}")
    print(f"Strike (opening 60s BRTI avg): {market.strike}   type={market.strike_type}")
    print(f"Window: {market.open_time:%H:%M:%S} -> {market.close_time:%H:%M:%S} UTC   "
          f"time left: {int(secs // 60)}m{int(secs % 60):02d}s")
    print(f"YES  bid {_fmt(book.best_bid(Side.YES))}  ask {_fmt(book.best_ask(Side.YES))}   "
          f"spread {_fmt(book.spread(Side.YES))}   mid {_fmt(book.mid(Side.YES))}")
    print(f"NO   bid {_fmt(book.best_bid(Side.NO))}  ask {_fmt(book.best_ask(Side.NO))}")
    imb = book.imbalance(levels=5)
    print(f"Depth top-5: YES bids {book.depth(Side.YES)}  NO bids {book.depth(Side.NO)}  "
          f"imbalance {'n/a' if imb is None else f'{imb:+.2f}'}")

    ask = book.best_ask(Side.YES)
    if ask is not None and ask > 0:
        budget = settings.risk.target_position_usd
        n = Decimal(int(budget / ask))
        if n > 0:
            taker = order_fee(n, ask, is_maker=False, fees=settings.fees)
            print(f"Example: buy {n} YES @ {_fmt(ask)} = ${n * ask:.2f} + taker fee ${taker} "
                  f"(break-even win prob {((n * ask + taker) / n) * 100:.1f}%)")

    print("Top of book (YES bids | NO bids):")
    for i in range(5):
        y = book.yes_bids[i] if i < len(book.yes_bids) else None
        n_ = book.no_bids[i] if i < len(book.no_bids) else None
        left = f"{_fmt(y.price)} x {y.qty:>8}" if y else " " * 20
        right = f"{_fmt(n_.price)} x {n_.qty:>8}" if n_ else ""
        print(f"   {left}   |   {right}")


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--watch", type=float, default=0, help="refresh interval in seconds")
    args = parser.parse_args()

    settings = load_settings()
    setup_logging(settings.log.level)
    env = settings.kalshi.market_data_env
    print(f"Reading {settings.kalshi.series_ticker} market data from {env.value.upper()} (read-only)")

    async with KalshiClient.for_env(settings.kalshi, env, authenticated=False) as client:
        while True:
            try:
                await snapshot(client, settings.kalshi.series_ticker, settings)
            except httpx.HTTPError as exc:
                print(f"Network/API error (will retry if --watch): {exc}")
                if not args.watch:
                    return 1
            if not args.watch:
                return 0
            await asyncio.sleep(args.watch)


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        pass
