from datetime import datetime, timezone
from decimal import Decimal as D

import httpx
import pytest
import respx
from cryptography.hazmat.primitives.asymmetric import rsa

from kbot.kalshi.auth import KalshiSigner
from kbot.kalshi.client import KalshiClient
from kbot.kalshi.errors import KalshiAuthError
from kbot.kalshi.models import Side
from kbot.market.discovery import find_current_market

BASE = "https://example.test/trade-api/v2"


def _market(ticker, open_t, close_t, status="active"):
    return {"ticker": ticker, "status": status, "open_time": open_t, "close_time": close_t, "floor_strike": 90000}


@respx.mock
async def test_balance_is_signed_and_parsed():
    route = respx.get(f"{BASE}/portfolio/balance").mock(
        return_value=httpx.Response(200, json={"balance": 10000, "balance_dollars": "100.0000", "portfolio_value": 0})
    )
    signer = KalshiSigner("kid", rsa.generate_private_key(public_exponent=65537, key_size=2048))
    async with KalshiClient(BASE, signer, reads_per_second=1000) as c:
        assert await c.get_balance() == D("100")
    sent = route.calls.last.request.headers
    assert sent["KALSHI-ACCESS-KEY"] == "kid"
    assert "KALSHI-ACCESS-SIGNATURE" in sent


async def test_auth_required_without_signer():
    async with KalshiClient(BASE, None) as c:
        with pytest.raises(KalshiAuthError):
            await c.get_balance()


@respx.mock
async def test_retries_on_429_then_succeeds(monkeypatch):
    async def no_sleep(*_):
        return None

    monkeypatch.setattr("kbot.kalshi.client.asyncio.sleep", no_sleep)
    respx.get(f"{BASE}/exchange/status").mock(
        side_effect=[httpx.Response(429), httpx.Response(200, json={"trading_active": True})]
    )
    async with KalshiClient(BASE, None, reads_per_second=1000) as c:
        assert (await c.get_exchange_status())["trading_active"] is True


@respx.mock
async def test_401_raises_auth_error():
    respx.get(f"{BASE}/portfolio/balance").mock(return_value=httpx.Response(401, text="bad sig"))
    signer = KalshiSigner("kid", rsa.generate_private_key(public_exponent=65537, key_size=2048))
    async with KalshiClient(BASE, signer, reads_per_second=1000) as c:
        with pytest.raises(KalshiAuthError):
            await c.get_balance()


@respx.mock
async def test_pagination_and_current_market_selection():
    page1 = {"markets": [_market("A", "2026-11-28T15:15:00Z", "2026-11-28T15:30:00Z")], "cursor": "c1"}
    page2 = {"markets": [_market("B", "2026-11-28T15:00:00Z", "2026-11-28T15:15:00Z")], "cursor": ""}
    route = respx.get(f"{BASE}/markets").mock(side_effect=[httpx.Response(200, json=page1), httpx.Response(200, json=page2)])

    now = datetime(2026, 11, 28, 15, 7, tzinfo=timezone.utc)
    async with KalshiClient(BASE, None, reads_per_second=1000) as c:
        m = await find_current_market(c, "KXBTC15M", now)
    assert m is not None and m.ticker == "B"
    assert route.calls[0].request.url.params["series_ticker"] == "KXBTC15M"
    assert route.calls[1].request.url.params["cursor"] == "c1"


@respx.mock
async def test_orderbook_endpoint():
    respx.get(f"{BASE}/markets/B/orderbook").mock(
        return_value=httpx.Response(200, json={"orderbook_fp": {"yes_dollars": [["0.4400", "3.00"]], "no_dollars": [["0.5300", "7.00"]]}})
    )
    async with KalshiClient(BASE, None, reads_per_second=1000) as c:
        book = await c.get_orderbook("B", depth=10)
    assert book.best_ask(Side.YES) == D("0.47")
    assert book.mid() == D("0.455")
