"""Typed views over Kalshi API payloads.

All prices are Decimal dollars (0.00-1.00 per contract) and all quantities are
Decimal contracts. Kalshi now sends prices as fixed-point dollar strings
(`*_dollars`) and counts as fixed-point strings (`*_fp`); older integer-cent
fields are accepted as a fallback so the parser survives API changes.

Order book note: Kalshi returns BIDS ONLY for each side. Because a YES contract
and a NO contract always sum to $1:
    best YES ask = 1 - best NO bid
    best NO  ask = 1 - best YES bid
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any

ONE = Decimal("1")
ZERO = Decimal("0")


class Side(str, Enum):
    YES = "yes"
    NO = "no"

    @property
    def other(self) -> "Side":
        return Side.NO if self is Side.YES else Side.YES


def _dec(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    return Decimal(str(value))


def _price(payload: dict[str, Any], name: str) -> Decimal | None:
    """Read `<name>_dollars`, falling back to legacy integer cents `<name>`."""
    dollars = _dec(payload.get(f"{name}_dollars"))
    if dollars is not None:
        return dollars
    cents = _dec(payload.get(name))
    return cents / 100 if cents is not None else None


def _count(payload: dict[str, Any], name: str) -> Decimal | None:
    fp = _dec(payload.get(f"{name}_fp"))
    return fp if fp is not None else _dec(payload.get(name))


def _ts(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    text = str(value).replace("Z", "+00:00")
    dt = datetime.fromisoformat(text)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class Market:
    ticker: str
    event_ticker: str
    status: str
    open_time: datetime | None
    close_time: datetime | None
    strike: Decimal | None  # the "target": opening 60s BRTI average
    strike_type: str | None
    yes_bid: Decimal | None
    yes_ask: Decimal | None
    no_bid: Decimal | None
    no_ask: Decimal | None
    last_price: Decimal | None
    volume: Decimal | None
    result: str | None
    raw: dict[str, Any] = field(repr=False, compare=False, default_factory=dict)

    @classmethod
    def from_api(cls, m: dict[str, Any]) -> "Market":
        return cls(
            ticker=m["ticker"],
            event_ticker=m.get("event_ticker", ""),
            status=m.get("status", ""),
            open_time=_ts(m.get("open_time")),
            close_time=_ts(m.get("close_time")),
            strike=_dec(m.get("floor_strike")),
            strike_type=m.get("strike_type"),
            yes_bid=_price(m, "yes_bid"),
            yes_ask=_price(m, "yes_ask"),
            no_bid=_price(m, "no_bid"),
            no_ask=_price(m, "no_ask"),
            last_price=_price(m, "last_price"),
            volume=_count(m, "volume"),
            result=m.get("result") or None,
            raw=m,
        )

    def is_live_at(self, now: datetime) -> bool:
        if self.open_time is None or self.close_time is None:
            return False
        return self.open_time <= now < self.close_time

    def seconds_to_close(self, now: datetime) -> float | None:
        if self.close_time is None:
            return None
        return (self.close_time - now).total_seconds()


@dataclass(frozen=True)
class Level:
    price: Decimal
    qty: Decimal


@dataclass(frozen=True)
class OrderBook:
    """Snapshot of one market's book. Bid lists are sorted best (highest) first."""

    ticker: str
    yes_bids: tuple[Level, ...]
    no_bids: tuple[Level, ...]
    fetched_at: datetime

    @classmethod
    def from_api(cls, ticker: str, payload: dict[str, Any], fetched_at: datetime | None = None) -> "OrderBook":
        when = fetched_at or datetime.now(timezone.utc)
        fp = payload.get("orderbook_fp")
        if fp is not None:
            yes = [Level(Decimal(p), Decimal(q)) for p, q in (fp.get("yes_dollars") or [])]
            no = [Level(Decimal(p), Decimal(q)) for p, q in (fp.get("no_dollars") or [])]
        else:  # legacy integer-cent format
            ob = payload.get("orderbook") or {}
            yes = [Level(Decimal(p) / 100, Decimal(q)) for p, q in (ob.get("yes") or [])]
            no = [Level(Decimal(p) / 100, Decimal(q)) for p, q in (ob.get("no") or [])]
        key = lambda lv: lv.price  # noqa: E731
        return cls(
            ticker=ticker,
            yes_bids=tuple(sorted((l for l in yes if l.qty > 0), key=key, reverse=True)),
            no_bids=tuple(sorted((l for l in no if l.qty > 0), key=key, reverse=True)),
            fetched_at=when,
        )

    # ---- bids / asks -------------------------------------------------
    def bids(self, side: Side) -> tuple[Level, ...]:
        return self.yes_bids if side is Side.YES else self.no_bids

    def best_bid(self, side: Side) -> Decimal | None:
        b = self.bids(side)
        return b[0].price if b else None

    def asks(self, side: Side) -> tuple[Level, ...]:
        """Ask levels for buying `side`, best (lowest) first, implied from the other side's bids."""
        return tuple(Level(ONE - lv.price, lv.qty) for lv in self.bids(side.other))

    def best_ask(self, side: Side) -> Decimal | None:
        a = self.asks(side)
        return a[0].price if a else None

    # ---- derived metrics --------------------------------------------
    def spread(self, side: Side = Side.YES) -> Decimal | None:
        bid, ask = self.best_bid(side), self.best_ask(side)
        return ask - bid if bid is not None and ask is not None else None

    def mid(self, side: Side = Side.YES) -> Decimal | None:
        bid, ask = self.best_bid(side), self.best_ask(side)
        if bid is None or ask is None:
            return None
        return (bid + ask) / 2

    def depth(self, side: Side, levels: int = 5) -> Decimal:
        """Total bid quantity on `side` across the top `levels` price levels."""
        return sum((lv.qty for lv in self.bids(side)[:levels]), ZERO)

    def imbalance(self, levels: int = 5) -> Decimal | None:
        """(YES bid depth - NO bid depth) / total, in [-1, 1]. Positive = buyers leaning YES."""
        y, n = self.depth(Side.YES, levels), self.depth(Side.NO, levels)
        total = y + n
        return (y - n) / total if total > 0 else None

    def ask_qty_up_to(self, side: Side, limit_price: Decimal) -> Decimal:
        """Contracts available to buy `side` at or below `limit_price`."""
        return sum((lv.qty for lv in self.asks(side) if lv.price <= limit_price), ZERO)
