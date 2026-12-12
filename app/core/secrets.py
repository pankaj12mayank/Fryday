"""Secret encryption/decryption using Fernet (AES-128-CBC + HMAC)."""

import base64
import hashlib
import logging

from cryptography.fernet import Fernet
from app.core.config import get_settings

logger = logging.getLogger("teampulse.secrets")

# Single canonical placeholder the UI compares against when round-tripping masks.
SECRET_MASK = "••••••••"


def _get_fernet() -> Fernet:
    """Return a Fernet instance using CONFIG_ENCRYPTION_KEY from settings."""
    settings = get_settings()
    key = settings.CONFIG_ENCRYPTION_KEY
    if not key:
        if settings.ENVIRONMENT == "production":
            raise RuntimeError(
                "CONFIG_ENCRYPTION_KEY must be set in production. Generate one with: "
                "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            )
        # Development fallback: stable key derived from SECRET_KEY. Rotating
        # SECRET_KEY makes existing secrets unreadable, so set a real key.
        logger.warning("CONFIG_ENCRYPTION_KEY is not set; deriving a development key from SECRET_KEY.")
        raw = settings.SECRET_KEY.encode("utf-8")
        key = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode("ascii")
    return Fernet(key.encode("ascii") if isinstance(key, str) else key)


def encrypt_secret(plaintext: str) -> str:
    """Encrypt a secret value for storage."""
    if not plaintext:
        return ""
    f = _get_fernet()
    return f.encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext: str) -> str:
    """Decrypt a secret value from storage."""
    if not ciphertext:
        return ""
    f = _get_fernet()
    try:
        return f.decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except Exception:  # noqa: BLE001 - corrupted data or a rotated key
        logger.error("Stored secret could not be decrypted (key rotated or data corrupted); returning empty.")
        return ""


def mask_secret(value: str | None, show_chars: int = 4) -> str:
    """Return a masked version of a secret for UI display."""
    if not value:
        return "••••••••"
    if len(value) <= show_chars:
        return "•" * len(value)
    return value[:show_chars] + "•" * (len(value) - show_chars)
