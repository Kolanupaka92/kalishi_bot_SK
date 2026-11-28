"""Async Kalshi REST client.

Design decisions:
- One client per environment. In Phase 1 we run two: an unauthenticated
  PROD client for realistic market data, and an authenticated DEMO client
  for checking auth (and, later, order flow).
- Retries only on transient failures (429, 5xx, network errors) with
  exponential backoff. 4xx errors surface immediately - retrying a bad
  request just burns rate limit.
- A small client-side rate limiter keeps us well under Kalshi's Basic
  tier (about 20 reads/s, 10 writes/s), so bursts can't get us throttled.
- No order-placement methods yet: Phase 1 is paper trading only.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, AsyncIterator

import httpx

from kbot.config import Environment, KalshiSettings
from kbot.kalshi.auth import KalshiSigner
from kbot.kalshi.errors import KalshiAPIError, KalshiAuthError
from kbot.kalshi.models import Market, OrderBook

log = logging.getLogger(__name__)

_RETRY_STATUS = {429, 500, 502, 503, 504}


class RateLimiter:
    """Enforces a minimum spacing between requests (simple and predictable)."""

    def __init__(self, per_second: float) -> None:
        self._interval = 1.0 / per_second
        self._lock = asyncio.Lock()
        self._next = 0.0

    async def wait(self) -> None:
        async with self._lock:
            now = time.monotonic()
            if now < self._next:
                await asyncio.sleep(self._next - now)
            self._next = max(now, self._next) + self._interval


class KalshiClient:
    def __init__(
        self,
        base_url: str,
        signer: KalshiSigner | None = None,
        *,
        env: Environment | None = None,
        timeout: float = 10.0,
        max_retries: int = 3,
        reads_per_second: float = 8.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.env = env
        self._signer = signer
        self._max_retries = max_retries
        self._limiter = RateLimiter(reads_per_second)
        self._http = httpx.AsyncClient(timeout=timeout, transport=transport)

    # ---- construction --------------------------------------------------
    @classmethod
    def for_env(cls, settings: KalshiSettings, env: Environment, *, authenticated: bool) -> "KalshiClient":
        signer = None
        if authenticated:
            key_id, key_path = settings.credentials(env)
            if not key_id or not key_path:
                raise KalshiAuthError(
                    f"Missing {env.value.upper()} credentials: set KALSHI_{env.value.upper()}_API_KEY_ID "
                    f"and KALSHI_{env.value.upper()}_PRIVATE_KEY_PATH in .env"
                )
            if not key_path.expanduser().exists():
                raise KalshiAuthError(f"Private key file not found: {key_path}")
            signer = KalshiSigner.from_file(key_id, key_path)
        return cls(settings.rest_url(env), signer, env=env)

    @property
    def authenticated(self) -> bool:
        return self._signer is not None

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> "KalshiClient":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    # ---- core request ---------------------------------------------------
    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        auth: bool = False,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        clean_params = {k: v for k, v in (params or {}).items() if v is not None}

        if auth and self._signer is None:
            raise KalshiAuthError(f"{method} {path} requires credentials")

        attempt = 0
        while True:
            attempt += 1
            await self._limiter.wait()
            headers = {"Accept": "application/json"}
            if self._signer is not None:
                # Sign fresh on every attempt: the timestamp is part of the signature.
                headers.update(self._signer.headers(method, url))
            try:
                resp = await self._http.request(method, url, params=clean_params, json=json, headers=headers)
            except httpx.TransportError as exc:
                if attempt > self._max_retries:
                    raise
                await self._backoff(attempt, f"network error: {exc!r}")
                continue

            if resp.status_code in _RETRY_STATUS and attempt <= self._max_retries:
                await self._backoff(attempt, f"HTTP {resp.status_code}")
                continue
            if resp.status_code in (401, 403):
                raise KalshiAuthError(f"HTTP {resp.status_code} from {path}: {resp.text[:300]}")
            if resp.status_code >= 400:
                raise KalshiAPIError(resp.status_code, resp.text[:300], _safe_json(resp))
            return _safe_json(resp) or {}

    async def _backoff(self, attempt: int, reason: str) -> None:
        delay = min(0.5 * 2 ** (attempt - 1), 8.0)
        log.warning("Kalshi request retry %d after %s (sleep %.1fs)", attempt, reason, delay)
        await asyncio.sleep(delay)

    # ---- exchange ---------------------------------------------------------
    async def get_exchange_status(self) -> dict[str, Any]:
        return await self._request("GET", "/exchange/status")

    # ---- portfolio (authenticated) ---------------------------------------
    async def get_balance(self) -> Decimal:
        """Available cash balance in dollars."""
        data = await self._request("GET", "/portfolio/balance", auth=True)
        if data.get("balance_dollars") is not None:
            return Decimal(str(data["balance_dollars"]))
        return Decimal(int(data["balance"])) / 100

    # ---- markets ---------------------------------------------------------
    async def iter_markets(
        self,
        *,
        series_ticker: str | None = None,
        event_ticker: str | None = None,
        status: str | None = None,
        min_close_ts: int | None = None,
        max_close_ts: int | None = None,
        page_size: int = 200,
        max_pages: int = 10,
    ) -> AsyncIterator[Market]:
        cursor: str | None = None
        for _ in range(max_pages):
            data = await self._request(
                "GET",
                "/markets",
                params={
                    "series_ticker": series_ticker,
                    "event_ticker": event_ticker,
                    "status": status,
                    "min_close_ts": min_close_ts,
                    "max_close_ts": max_close_ts,
                    "limit": page_size,
                    "cursor": cursor,
                },
            )
            for m in data.get("markets") or []:
                yield Market.from_api(m)
            cursor = data.get("cursor") or None
            if not cursor:
                return

    async def get_markets(self, **kwargs: Any) -> list[Market]:
        return [m async for m in self.iter_markets(**kwargs)]

    async def get_market(self, ticker: str) -> Market:
        data = await self._request("GET", f"/markets/{ticker}")
        return Market.from_api(data["market"])

    async def get_orderbook(self, ticker: str, depth: int = 0) -> OrderBook:
        data = await self._request("GET", f"/markets/{ticker}/orderbook", params={"depth": depth or None})
        return OrderBook.from_api(ticker, data, fetched_at=datetime.now(timezone.utc))


def _safe_json(resp: httpx.Response) -> dict[str, Any] | None:
    try:
        body = resp.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else {"data": body}
