"""Restore a Fryday database backup from local file or S3-compatible storage.

Usage:
  python scripts/restore_db.py --file Fryday_backup_YYYYMMDD_HHMMSS.zip.enc
  python scripts/restore_db.py --file Fryday_backup_....zip.enc --from-s3
  python scripts/restore_db.py --latest --from-s3
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.services.backup_service import download_backup_from_s3, list_database_backups, restore_database_backup  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Restore Fryday database backup")
    parser.add_argument("--file", help="Backup filename (.zip or .zip.enc)")
    parser.add_argument("--latest", action="store_true", help="Use latest local/S3 backup")
    parser.add_argument("--from-s3", action="store_true", help="Download backup from S3 before restore")
    parser.add_argument("--yes", action="store_true", help="Confirm destructive restore")
    args = parser.parse_args()

    if not args.yes:
        print("Refusing to restore without --yes. This operation replaces database contents.")
        return 2

    filename = args.file
    if args.latest:
        backups = list_database_backups()
        if not backups:
            print("No local backups found.")
            return 1
        filename = backups[0]["filename"]

    if not filename:
        print("Provide --file or --latest")
        return 2

    if args.from_s3:
        dest = Path(get_settings().BACKUP_DIR).resolve() / filename
        download_backup_from_s3(filename, dest)
        print(f"Downloaded {filename} from S3 to {dest}")

    db = SessionLocal()
    try:
        result = restore_database_backup(db, filename)
        db.commit()
        print(json.dumps(result, indent=2, default=str))
        return 0
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())