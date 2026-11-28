"""Kalshi API request signing.

Kalshi signs every authenticated request with your private key:
    message   = f"{timestamp_ms}{METHOD}{path_without_query}"
    signature = base64(sign(private_key, message))
RSA keys use RSA-PSS / SHA-256 / MGF1(SHA-256) / salt = digest length.
Ed25519 keys sign the message directly. Both key types are supported.

The path must include the /trade-api/v2 prefix and must NOT include the
query string - that is the most common cause of 401 errors.
"""

from __future__ import annotations

import base64
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa

PrivateKey = rsa.RSAPrivateKey | ed25519.Ed25519PrivateKey


def load_private_key(path: Path | str) -> PrivateKey:
    """Load a PEM private key (RSA or Ed25519) from disk."""
    data = Path(path).expanduser().read_bytes()
    return load_private_key_pem(data)


def load_private_key_pem(pem: bytes) -> PrivateKey:
    key = serialization.load_pem_private_key(pem, password=None)
    if not isinstance(key, (rsa.RSAPrivateKey, ed25519.Ed25519PrivateKey)):
        raise ValueError("Unsupported key type: Kalshi uses RSA or Ed25519 keys")
    return key


def sign_message(key: PrivateKey, message: str) -> str:
    raw = message.encode("utf-8")
    if isinstance(key, ed25519.Ed25519PrivateKey):
        sig = key.sign(raw)
    else:
        sig = key.sign(
            raw,
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
            hashes.SHA256(),
        )
    return base64.b64encode(sig).decode("ascii")


@dataclass(frozen=True)
class KalshiSigner:
    api_key_id: str
    private_key: PrivateKey

    @classmethod
    def from_file(cls, api_key_id: str, key_path: Path | str) -> "KalshiSigner":
        return cls(api_key_id=api_key_id, private_key=load_private_key(key_path))

    def headers(self, method: str, url_or_path: str, timestamp_ms: int | None = None) -> dict[str, str]:
        """Return the three KALSHI-ACCESS-* headers for one request."""
        ts = str(timestamp_ms if timestamp_ms is not None else int(time.time() * 1000))
        path = urlsplit(url_or_path).path  # strips scheme/host/query
        message = f"{ts}{method.upper()}{path}"
        return {
            "KALSHI-ACCESS-KEY": self.api_key_id,
            "KALSHI-ACCESS-TIMESTAMP": ts,
            "KALSHI-ACCESS-SIGNATURE": sign_message(self.private_key, message),
        }
