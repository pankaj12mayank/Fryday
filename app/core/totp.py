"""Time-based One-Time Password (RFC 6238 / TOTP) helpers.

Implemented with the Python standard library (``hmac`` + ``hashlib``) so the
backend does not need an extra dependency. Compatible with Google
Authenticator, Microsoft Authenticator, Authy, 1Password and similar apps.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote, urlencode

DEFAULT_DIGITS = 6
DEFAULT_PERIOD = 30
DEFAULT_WINDOW = 1  # accept the previous/next step to tolerate clock drift


def generate_totp_secret(num_bytes: int = 20) -> str:
    """Return a new URL-safe base32 secret (160 bits by default)."""
    return base64.b32encode(secrets.token_bytes(num_bytes)).decode("ascii").rstrip("=")


def _decode_secret(secret: str) -> bytes:
    cleaned = (secret or "").strip().replace(" ", "").upper()
    if not cleaned:
        raise ValueError("TOTP secret is empty.")
    padding = "=" * (-len(cleaned) % 8)
    return base64.b32decode(cleaned + padding, casefold=True)


def _hotp(secret: str, counter: int, digits: int = DEFAULT_DIGITS) -> str:
    key = _decode_secret(secret)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10**digits)
    return str(code).zfill(digits)


def totp_at(secret: str, at: float | None = None, period: int = DEFAULT_PERIOD, digits: int = DEFAULT_DIGITS) -> str:
    """Return the TOTP code valid at ``at`` (epoch seconds)."""
    counter = int((at if at is not None else time.time()) // period)
    return _hotp(secret, counter, digits)


def verify_totp(
    secret: str,
    code: str,
    *,
    at: float | None = None,
    period: int = DEFAULT_PERIOD,
    digits: int = DEFAULT_DIGITS,
    window: int = DEFAULT_WINDOW,
) -> bool:
    """Constant-time verification of a submitted TOTP code."""
    submitted = (code or "").strip().replace(" ", "")
    if not secret or not submitted.isdigit() or len(submitted) != digits:
        return False
    counter = int((at if at is not None else time.time()) // period)
    try:
        for shift in range(-window, window + 1):
            expected = _hotp(secret, counter + shift, digits)
            if hmac.compare_digest(expected, submitted):
                return True
    except (ValueError, TypeError):
        return False
    return False


def provisioning_uri(secret: str, account_email: str, issuer: str = "Fryday") -> str:
    """Build an ``otpauth://`` URI that authenticator apps can scan/import."""
    label = quote(f"{issuer}:{account_email}")
    params = urlencode(
        {
            "secret": secret,
            "issuer": issuer,
            "algorithm": "SHA1",
            "digits": DEFAULT_DIGITS,
            "period": DEFAULT_PERIOD,
        }
    )
    return f"otpauth://totp/{label}?{params}"
