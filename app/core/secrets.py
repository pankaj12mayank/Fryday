"""Secret encryption/decryption using Fernet (AES-128-CBC + HMAC)."""

from cryptography.fernet import Fernet
from app.core.config import get_settings


def _get_fernet() -> Fernet:
    """Return a Fernet instance using CONFIG_ENCRYPTION_KEY from settings."""
    settings = get_settings()
    key = settings.CONFIG_ENCRYPTION_KEY
    if not key:
        # Generate a key for development; in production this MUST be set via env var
        import base64
        # Derive a stable key from SECRET_KEY for dev consistency
        # In production, always set CONFIG_ENCRYPTION_KEY explicitly
        raw = settings.SECRET_KEY.encode("utf-8")
        # Pad or truncate to 32 bytes, then base64 encode
        import hashlib
        key_bytes = hashlib.sha256(raw).digest()
        key = base64.urlsafe_b64encode(key_bytes).decode("ascii")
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
    except Exception:
        # If decryption fails (e.g., key rotation, corrupted data), return empty
        return ""


def mask_secret(value: str | None, show_chars: int = 4) -> str:
    """Return a masked version of a secret for UI display."""
    if not value:
        return "••••••••"
    if len(value) <= show_chars:
        return "•" * len(value)
    return value[:show_chars] + "•" * (len(value) - show_chars)
