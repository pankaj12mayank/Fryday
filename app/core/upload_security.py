"""Strict uploaded file validation: sanitized filenames, extension whitelist, size limit, and magic-byte signatures."""

from pathlib import Path
import re
from fastapi import HTTPException, status

from app.core.config import get_settings

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_OLE2_MAGIC = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"


def sanitize_filename(filename: str | None, default: str = "upload.bin") -> str:
    """Strip directory components and dangerous characters from uploaded filenames."""
    base = Path(filename or default).name.strip()
    if not base or base in (".", ".."):
        base = default
    cleaned = _SAFE_NAME_RE.sub("_", base)
    return cleaned[:180]


async def read_upload_limited(file) -> bytes:
    """Read an UploadFile in chunks and abort as soon as the size limit is hit.

    ``validate_uploaded_file`` still re-checks the final size, but this avoids
    buffering an arbitrarily large request body in memory first.
    """
    settings = get_settings()
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File exceeds {settings.MAX_UPLOAD_SIZE_MB} MB upload limit.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def validate_uploaded_file(
    raw_bytes: bytes,
    filename: str | None,
    allowed_extensions: tuple[str, ...],
) -> tuple[str, str]:
    """
    Validate file size, extension whitelist, and binary magic bytes / text encoding.
    Returns (sanitized_filename, lowercase_extension).
    """
    settings = get_settings()
    safe_name = sanitize_filename(filename)

    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty.")

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds {settings.MAX_UPLOAD_SIZE_MB} MB upload limit.",
        )

    ext = Path(safe_name).suffix.lower()
    if ext not in allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file extension '{ext or '(none)'}'. Allowed: {', '.join(allowed_extensions)}.",
        )

    # Reject HTML/script payloads masquerading as data files
    head_lower = raw_bytes[:512].lstrip().lower()
    if ext in (".txt", ".csv") and (
        head_lower.startswith(b"<script")
        or head_lower.startswith(b"<!doctype html")
        or head_lower.startswith(b"<html")
        or b"\x00" in raw_bytes[:4096]
    ):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Rejected suspicious or binary payload inside text/CSV upload.",
        )

    if ext == ".pdf":
        # PDF signature %PDF- must appear at file start (allowing minor whitespace BOM)
        if not raw_bytes.lstrip()[:5].startswith(b"%PDF-"):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="Invalid PDF file signature (magic bytes %PDF- not found).",
            )
    elif ext == ".xlsx":
        if not raw_bytes.startswith(b"PK\x03\x04") and not raw_bytes.startswith(b"PK\x05\x06"):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="Invalid XLSX workbook signature (corrupt or spoofed .xlsx file).",
            )
    elif ext == ".xls":
        if not raw_bytes.startswith(_OLE2_MAGIC) and not raw_bytes.startswith(b"PK\x03\x04"):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="Invalid XLS workbook signature.",
            )
    elif ext in (".txt", ".csv"):
        try:
            raw_bytes[:65536].decode("utf-8")
        except UnicodeDecodeError:
            try:
                raw_bytes[:65536].decode("cp1252")
            except UnicodeDecodeError as exc:
                raise HTTPException(
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                    detail="Uploaded text/CSV file is not valid readable text.",
                ) from exc

    return safe_name, ext
