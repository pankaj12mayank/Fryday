"""Database backup creation, listing, integrity verification, restore, encryption, and S3-compatible offsite storage."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import logging
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import HTTPException, status
from sqlalchemy import Date, DateTime, Time, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import Base
from app.core.upload_security import sanitize_filename

logger = logging.getLogger("teampulse.backup")


def _json_default(obj):
    if isinstance(obj, (datetime, date, time)):
        return obj.isoformat()
    return str(obj)


def _file_sha256(path: Path) -> str:
    """SHA-256 of the stored artifact (chunked, no full-file read)."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _current_schema_revision(db: Session) -> str | None:
    """Alembic revision currently applied, or None when unknown (e.g. tests)."""
    try:
        return db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:  # noqa: BLE001 - table may not exist outside migrations
        return None


def _backup_root() -> Path:
    root = Path(get_settings().BACKUP_DIR).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _backup_fernet():
    """Fernet for backup-at-rest encryption. Uses BACKUP_ENCRYPTION_KEY, else CONFIG_ENCRYPTION_KEY, else derived key."""
    import base64
    import hashlib as _hl
    from cryptography.fernet import Fernet

    settings = get_settings()
    key = settings.BACKUP_ENCRYPTION_KEY or settings.CONFIG_ENCRYPTION_KEY
    if not key:
        if settings.ENVIRONMENT == "production":
            raise RuntimeError("BACKUP_ENCRYPTION_KEY or CONFIG_ENCRYPTION_KEY must be set in production.")
        logger.warning("No backup encryption key configured; deriving a development key from SECRET_KEY.")
        raw = settings.SECRET_KEY.encode("utf-8")
        key = base64.urlsafe_b64encode(_hl.sha256(raw).digest()).decode("ascii")
    return Fernet(key.encode("ascii") if isinstance(key, str) else key)


def encrypt_backup_file(path: Path) -> Path:
    """Encrypt a backup archive in-place as <name>.enc and remove plaintext."""
    enc_path = path.with_name(path.name + ".enc")
    f = _backup_fernet()
    enc_path.write_bytes(f.encrypt(path.read_bytes()))
    path.unlink(missing_ok=True)
    return enc_path


def decrypt_backup_file(path: Path, out_path: Path | None = None) -> Path:
    """Decrypt a .enc backup archive to a plaintext zip path."""
    if not path.name.endswith(".enc"):
        return path
    target = out_path or path.with_suffix("")  # strip .enc
    f = _backup_fernet()
    target.write_bytes(f.decrypt(path.read_bytes()))
    return target


def _s3_enabled() -> bool:
    s = get_settings()
    return bool(s.BACKUP_S3_ENDPOINT_URL and s.BACKUP_S3_ACCESS_KEY_ID and s.BACKUP_S3_SECRET_ACCESS_KEY and s.BACKUP_S3_BUCKET)


def _s3_client():
    import boto3
    from botocore.config import Config

    s = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=s.BACKUP_S3_ENDPOINT_URL,
        aws_access_key_id=s.BACKUP_S3_ACCESS_KEY_ID,
        aws_secret_access_key=s.BACKUP_S3_SECRET_ACCESS_KEY,
        region_name=s.BACKUP_S3_REGION or "auto",
        config=Config(signature_version="s3v4"),
    )


def upload_backup_to_s3(path: Path) -> dict | None:
    """Upload a backup file to S3-compatible storage. Returns upload metadata or None when disabled."""
    if not _s3_enabled() or not path.exists():
        return None
    s = get_settings()
    key = f"{s.BACKUP_S3_PREFIX.strip('/')}/{path.name}"
    client = _s3_client()
    extra = {"ContentType": "application/octet-stream"}
    client.upload_file(str(path), s.BACKUP_S3_BUCKET, key, ExtraArgs=extra)
    logger.info("Backup uploaded to s3://%s/%s", s.BACKUP_S3_BUCKET, key)
    return {"bucket": s.BACKUP_S3_BUCKET, "key": key, "endpoint": s.BACKUP_S3_ENDPOINT_URL}


def download_backup_from_s3(filename: str, dest: Path) -> Path:
    """Download a backup object from S3-compatible storage into dest."""
    if not _s3_enabled():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="S3 backup storage is not configured.")
    s = get_settings()
    key = f"{s.BACKUP_S3_PREFIX.strip('/')}/{filename}"
    client = _s3_client()
    dest.parent.mkdir(parents=True, exist_ok=True)
    client.download_file(s.BACKUP_S3_BUCKET, key, str(dest))
    return dest


def prune_local_backups(retention_days: int | None = None) -> list[str]:
    """Delete local backup archives older than retention_days."""
    s = get_settings()
    days = retention_days if retention_days is not None else int(s.BACKUP_RETENTION_DAYS)
    if days <= 0:
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    removed: list[str] = []
    for p in _backup_root().iterdir():
        if not p.is_file() or not (p.name.startswith("Fryday_backup_") and (p.name.endswith(".zip") or p.name.endswith(".zip.enc"))):
            continue
        mtime = datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc)
        if mtime < cutoff:
            p.unlink(missing_ok=True)
            removed.append(p.name)
    return removed


def prune_s3_backups(retention_days: int | None = None) -> list[str]:
    """Delete remote S3 backup objects older than retention_days."""
    if not _s3_enabled():
        return []
    s = get_settings()
    days = retention_days if retention_days is not None else int(s.BACKUP_S3_RETENTION_DAYS)
    if days <= 0:
        return []
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    client = _s3_client()
    prefix = s.BACKUP_S3_PREFIX.strip("/") + "/"
    removed: list[str] = []
    paginator = client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=s.BACKUP_S3_BUCKET, Prefix=prefix):
        for obj in page.get("Contents", []):
            lm = obj.get("LastModified")
            if lm and lm < cutoff:
                client.delete_object(Bucket=s.BACKUP_S3_BUCKET, Key=obj["Key"])
                removed.append(obj["Key"])
    return removed


def _coerce_row_values(table, row: dict) -> dict:
    """Convert serialized ISO strings back to native Python date/datetime/time objects for SQLAlchemy insert."""
    coerced: dict = {}
    for col in table.columns:
        if col.name not in row:
            continue
        val = row[col.name]
        if val is None:
            coerced[col.name] = None
            continue
        if isinstance(col.type, DateTime) and isinstance(val, str):
            coerced[col.name] = datetime.fromisoformat(val)
        elif isinstance(col.type, Date) and not isinstance(col.type, DateTime) and isinstance(val, str):
            coerced[col.name] = date.fromisoformat(val[:10])
        elif isinstance(col.type, Time) and isinstance(val, str):
            coerced[col.name] = time.fromisoformat(val)
        else:
            coerced[col.name] = val
    return coerced


def create_database_backup(db: Session, *, encrypt: bool | None = None, upload_s3: bool = True, prune: bool = True) -> dict:
    """Create a compressed, SHA-256 verified ZIP backup of all Fryday tables in topological order."""
    root = _backup_root()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    archive_name = f"Fryday_backup_{stamp}.zip"
    archive_path = root / archive_name

    counter = 1
    while archive_path.exists() or archive_path.with_name(archive_name + ".enc").exists():
        archive_name = f"Fryday_backup_{stamp}_{counter}.zip"
        archive_path = root / archive_name
        counter += 1

    table_counts: dict[str, int] = {}
    file_checksums: dict[str, str] = {}
    total_rows = 0
    dialect = db.bind.dialect.name if db.bind else "unknown"

    # Read every table inside ONE snapshot so concurrent writes cannot produce
    # orphan or duplicated rows in the backup (PostgreSQL REPEATABLE READ).
    read_db = db
    snapshot_session: Session | None = None
    if dialect == "postgresql":
        try:
            snapshot_bind = db.get_bind().execution_options(isolation_level="REPEATABLE READ")
            snapshot_session = Session(bind=snapshot_bind)
            read_db = snapshot_session
        except Exception as exc:  # noqa: BLE001 - fall back to the normal session
            logger.warning("Backup snapshot isolation unavailable: %s", exc)

    try:
        with ZipFile(archive_path, mode="w", compression=ZIP_DEFLATED) as zf:
            for table in Base.metadata.sorted_tables:
                rows = [dict(row._mapping) for row in read_db.execute(select(table)).fetchall()]
                count = len(rows)
                table_counts[table.name] = count
                total_rows += count

                payload_bytes = json.dumps(rows, default=_json_default, indent=2).encode("utf-8")
                rel_path = f"data/{table.name}.json"
                file_checksums[rel_path] = hashlib.sha256(payload_bytes).hexdigest()
                zf.writestr(rel_path, payload_bytes)

            manifest = {
                "application": get_settings().APP_NAME,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "database_dialect": dialect,
                "alembic_revision": _current_schema_revision(read_db),
                "table_count": len(table_counts),
                "total_rows": total_rows,
                "tables": table_counts,
                "sha256_files": file_checksums,
            }
            zf.writestr("manifest.json", json.dumps(manifest, indent=2).encode("utf-8"))
    finally:
        if snapshot_session is not None:
            snapshot_session.close()

    # Encrypt by default: an unencrypted backup exposes password hashes, TOTP
    # secrets and API keys, and may be uploaded to S3.
    do_encrypt = True if encrypt is None else encrypt
    final_path = encrypt_backup_file(archive_path) if do_encrypt else archive_path
    archive_sha256 = _file_sha256(final_path)

    s3_info = upload_backup_to_s3(final_path) if upload_s3 else None
    pruned_local: list[str] = []
    pruned_s3: list[str] = []
    if prune:
        pruned_local = prune_local_backups()
        pruned_s3 = prune_s3_backups()

    return {
        "filename": final_path.name,
        "size_bytes": final_path.stat().st_size,
        "table_count": len(table_counts),
        "total_rows": total_rows,
        "sha256": archive_sha256,
        "encrypted": final_path.name.endswith(".enc"),
        "s3": s3_info,
        "pruned_local": pruned_local,
        "pruned_s3": pruned_s3,
        "created_at": datetime.fromtimestamp(final_path.stat().st_mtime, tz=timezone.utc).isoformat(),
    }


def list_database_backups() -> list[dict]:
    """List existing database backup archives sorted newest first."""
    root = _backup_root()
    items: list[dict] = []
    patterns = ["Fryday_backup_*.zip", "Fryday_backup_*.zip.enc"]
    files: list[Path] = []
    for pat in patterns:
        files.extend(root.glob(pat))
    for p in sorted(set(files), key=lambda x: x.stat().st_mtime, reverse=True):
        st = p.stat()
        meta: dict = {"table_count": None, "total_rows": None}
        try:
            plain = p
            tmp = None
            if p.name.endswith(".enc"):
                tmp = p.with_name(p.stem + ".tmpread.zip")
                plain = decrypt_backup_file(p, tmp)
            with ZipFile(plain, "r") as zf:
                if "manifest.json" in zf.namelist():
                    m = json.loads(zf.read("manifest.json").decode("utf-8"))
                    meta["table_count"] = m.get("table_count")
                    meta["total_rows"] = m.get("total_rows")
            if tmp and tmp.exists():
                tmp.unlink(missing_ok=True)
        except Exception:
            pass
        items.append({
            "filename": p.name,
            "size_bytes": st.st_size,
            "table_count": meta["table_count"],
            "total_rows": meta["total_rows"],
            "encrypted": p.name.endswith(".enc"),
            "created_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
        })
    return items


def resolve_backup_path(filename: str) -> Path:
    """Safely resolve a backup archive inside BACKUP_DIR, blocking path traversal."""
    root = _backup_root()
    clean = sanitize_filename(filename, default="")
    if not (clean.endswith(".zip") or clean.endswith(".zip.enc")) or clean != filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid backup filename.")
    candidate = (root / clean).resolve()
    if candidate.parent != root or not candidate.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Backup archive not found.")
    return candidate


def delete_database_backup(filename: str) -> dict:
    """Delete a single local backup archive after validating its path."""
    path = resolve_backup_path(filename)
    size_bytes = path.stat().st_size
    path.unlink(missing_ok=False)
    logger.info("Backup deleted: %s", path.name)
    return {"filename": path.name, "size_bytes": size_bytes, "deleted": True}


def restore_database_backup(db: Session, filename: str) -> dict:
    """
    Verify SHA-256 checksums of a backup archive and restore all tables atomically
    in foreign-key topological order inside a single database transaction.
    Supports plain .zip and encrypted .zip.enc archives.
    """
    archive_path = resolve_backup_path(filename)
    tmp_plain: Path | None = None
    read_path = archive_path
    if archive_path.name.endswith(".enc"):
        tmp_plain = archive_path.with_name(archive_path.stem + ".restoretmp.zip")
        read_path = decrypt_backup_file(archive_path, tmp_plain)

    try:
        table_data: dict[str, list[dict]] = {}
        with ZipFile(read_path, "r") as zf:
            if "manifest.json" not in zf.namelist():
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Backup archive missing manifest.json.")
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            checksums = manifest.get("sha256_files", {})
            for rel_path, expected_hash in checksums.items():
                if rel_path not in zf.namelist():
                    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Corrupt backup: missing {rel_path}.")
                raw = zf.read(rel_path)
                actual_hash = hashlib.sha256(raw).hexdigest()
                if actual_hash != expected_hash:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Backup integrity check failed for {rel_path}.",
                    )
                tname = Path(rel_path).stem
                table_data[tname] = json.loads(raw.decode("utf-8"))

            # Refuse to load an old schema into a newer database.
            backup_revision = manifest.get("alembic_revision")
            current_revision = _current_schema_revision(db)
            if backup_revision and current_revision and backup_revision != current_revision:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Backup schema revision {backup_revision} does not match the current "
                        f"database revision {current_revision}. Run the matching migrations first."
                    ),
                )

        # Only touch tables that the backup actually contains, and keep a
        # verified safety copy of the current data before the destructive step.
        restore_tables = [table for table in Base.metadata.sorted_tables if table.name in table_data]
        safety = create_database_backup(db, encrypt=True, upload_s3=False, prune=False)

        restored_rows = 0
        restored_tables = 0
        dialect = db.bind.dialect.name if db.bind else ""

        with db.begin_nested():
            for table in reversed(restore_tables):
                db.execute(table.delete())

            for table in restore_tables:
                raw_rows = table_data.get(table.name, [])
                if not raw_rows:
                    continue
                prepared = [_coerce_row_values(table, r) for r in raw_rows]
                db.execute(table.insert(), prepared)
                restored_rows += len(prepared)
                restored_tables += 1

                if dialect == "postgresql" and "id" in table.c:
                    db.execute(
                        text(
                            "SELECT setval(pg_get_serial_sequence(:tname, 'id'), "
                            "COALESCE((SELECT MAX(id) FROM " + table.name + "), 1), true)"
                        ),
                        {"tname": table.name},
                    )

        return {
            "restored_from": archive_path.name,
            "restored_tables": restored_tables,
            "restored_rows": restored_rows,
            "safety_backup": safety["filename"],
        }
    finally:
        if tmp_plain and tmp_plain.exists():
            tmp_plain.unlink(missing_ok=True)