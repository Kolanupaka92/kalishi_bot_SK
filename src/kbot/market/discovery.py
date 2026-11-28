"""Find the KXBTC15M window that is trading right now.

A new market opens every 15 minutes. The "current" market is the open one
whose [open_time, close_time) contains now. If several qualify (overlap
around the roll), we take the one closing soonest.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from kbot.kalshi.client import KalshiClient
from kbot.kalshi.models import Market

log = logging.getLogger(__name__)

WINDOW = timedelta(minutes=15)


def pick_current(markets: list[Market], now: datetime) -> Market | None:
    live = [m for m in markets if m.is_live_at(now) and m.status in ("open", "active")]
    if not live:
        return None
    return min(live, key=lambda m: m.close_time)  # type: ignore[arg-type, return-value]


async def find_current_market(
    client: KalshiClient, series_ticker: str, now: datetime | None = None
) -> Market | None:
    now = now or datetime.now(timezone.utc)
    # Only markets closing within the next ~2 windows; keeps the query small.
    markets = await client.get_markets(
        series_ticker=series_ticker,
        status="open",
        min_close_ts=int(now.timestamp()),
        max_close_ts=int((now + 2 * WINDOW).timestamp()),
    )
    current = pick_current(markets, now)
    if current is None:
        log.info("No live %s market at %s (%d open candidates)", series_ticker, now.isoformat(), len(markets))
    return current
