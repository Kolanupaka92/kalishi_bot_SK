import base64

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa

from kbot.kalshi.auth import KalshiSigner, load_private_key


def _write_key(tmp_path, key, name="k.pem"):
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    p = tmp_path / name
    p.write_bytes(pem)
    return p


def test_rsa_signature_verifies_and_strips_query(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    signer = KalshiSigner.from_file("key-id", _write_key(tmp_path, key))
    url = "https://external-api.demo.kalshi.co/trade-api/v2/portfolio/orders?limit=5"
    h = signer.headers("get", url, timestamp_ms=1700000000000)

    assert h["KALSHI-ACCESS-KEY"] == "key-id"
    assert h["KALSHI-ACCESS-TIMESTAMP"] == "1700000000000"
    expected_msg = b"1700000000000GET/trade-api/v2/portfolio/orders"  # no query string
    key.public_key().verify(
        base64.b64decode(h["KALSHI-ACCESS-SIGNATURE"]),
        expected_msg,
        padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.DIGEST_LENGTH),
        hashes.SHA256(),
    )


def test_ed25519_signature_verifies(tmp_path):
    key = ed25519.Ed25519PrivateKey.generate()
    signer = KalshiSigner("id", load_private_key(_write_key(tmp_path, key)))
    h = signer.headers("POST", "/trade-api/v2/portfolio/orders", timestamp_ms=1)
    key.public_key().verify(base64.b64decode(h["KALSHI-ACCESS-SIGNATURE"]), b"1POST/trade-api/v2/portfolio/orders")
