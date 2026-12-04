"""Create an encrypted database backup and optionally upload to S3-compatible storage.

Usage:
  python scripts/backup_db.py
  python scripts/backup_db.py --no-encrypt --no-s3
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.database import SessionLocal  # noqa: E402
from app.services.backup_service import create_database_backup  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Create Fryday database backup")
    parser.add_argument("--no-encrypt", action="store_true", help="Do not encrypt the backup archive")
    parser.add_argument("--no-s3", action="store_true", help="Do not upload to S3-compatible storage")
    parser.add_argument("--no-prune", action="store_true", help="Do not prune old backups")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        result = create_database_backup(
            db,
            encrypt=False if args.no_encrypt else None,
            upload_s3=not args.no_s3,
            prune=not args.no_prune,
        )
        print(json.dumps(result, indent=2, default=str))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())