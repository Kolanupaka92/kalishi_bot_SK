from datetime import datetime, timezone
from decimal import Decimal as D

from kbot.kalshi.models import Market, OrderBook, Side

FP_BOOK = {
    "orderbook_fp": {
        # Kalshi sorts ascending; best bid is the LAST element
        "yes_dollars": [["0.4000", "50.00"], ["0.4500", "10.00"], ["0.4700", "20.00"]],
        "no_dollars": [["0.4800", "30.00"], ["0.5100", "5.00"]],
    }
}


def test_orderbook_bids_and_implied_asks():
    b = OrderBook.from_api("T", FP_BOOK)
    assert b.best_bid(Side.YES) == D("0.47")
    assert b.best_bid(Side.NO) == D("0.51")
    assert b.best_ask(Side.YES) == D("0.49")  # 1 - 0.51
    assert b.best_ask(Side.NO) == D("0.53")  # 1 - 0.47
    assert b.spread(Side.YES) == D("0.02")
    assert b.mid(Side.YES) == D("0.48")
    assert [lv.price for lv in b.asks(Side.YES)] == [D("0.49"), D("0.52")]


def test_depth_imbalance_and_ask_qty():
    b = OrderBook.from_api("T", FP_BOOK)
    assert b.depth(Side.YES) == D("80")
    assert b.depth(Side.NO) == D("35")
    assert b.imbalance() == (D("80") - D("35")) / D("115")
    assert b.ask_qty_up_to(Side.YES, D("0.50")) == D("5")
    assert b.ask_qty_up_to(Side.YES, D("0.52")) == D("35")


def test_legacy_cent_book_and_empty_book():
    b = OrderBook.from_api("T", {"orderbook": {"yes": [[40, 10]], "no": None}})
    assert b.best_bid(Side.YES) == D("0.40")
    assert b.best_ask(Side.YES) is None
    assert b.imbalance() == D("1")
    empty = OrderBook.from_api("T", {"orderbook_fp": {"yes_dollars": [], "no_dollars": []}})
    assert empty.mid() is None and empty.imbalance() is None


def test_market_parse_and_timing():
    m = Market.from_api(
        {
            "ticker": "KXBTC15M-26NOV281015-15",
            "event_ticker": "KXBTC15M-26NOV281015",
            "status": "active",
            "open_time": "2026-11-28T15:00:00Z",
            "close_time": "2026-11-28T15:15:00Z",
            "floor_strike": 91234.56,
            "strike_type": "greater_or_equal",
            "yes_bid_dollars": "0.4700",
            "yes_ask_dollars": "0.4900",
            "volume_fp": "1234.00",
        }
    )
    assert m.strike == D("91234.56")
    assert m.yes_ask == D("0.49")
    now = datetime(2026, 11, 28, 15, 10, tzinfo=timezone.utc)
    assert m.is_live_at(now)
    assert m.seconds_to_close(now) == 300
    assert not m.is_live_at(datetime(2026, 11, 28, 15, 15, tzinfo=timezone.utc))
