from __future__ import annotations


class KalshiError(Exception):
    """Base error for the Kalshi client."""


class KalshiAuthError(KalshiError):
    """Missing credentials or a 401/403 from Kalshi."""


class KalshiAPIError(KalshiError):
    def __init__(self, status_code: int, message: str, body: object | None = None) -> None:
        super().__init__(f"HTTP {status_code}: {message}")
        self.status_code = status_code
        self.body = body
