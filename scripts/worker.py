"""Dedicated scheduler worker process.

Runs APScheduler jobs (including nightly encrypted backup) without serving HTTP.
"""

from __future__ import annotations

import logging
import signal
import sys
import time
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.database import SessionLocal  # noqa: E402
from app.core.logging_config import configure_logging  # noqa: E402
from app.services.scheduler_service import ensure_default_jobs, sync_scheduler_jobs  # noqa: E402
from app.services.settings_service import ensure_defaults  # noqa: E402

configure_logging()
logger = logging.getLogger("teampulse.worker")
_STOP = False


def _handle_stop(*_args):
    global _STOP
    _STOP = True


def main() -> int:
    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)

    db = SessionLocal()
    scheduler = BackgroundScheduler()
    try:
        ensure_defaults(db)
        ensure_default_jobs(db)
        scheduler.start()
        sync_scheduler_jobs(scheduler, db)
        logger.info("Worker scheduler started")
        while not _STOP:
            time.sleep(2)
        return 0
    finally:
        try:
            scheduler.shutdown(wait=False)
        except Exception:
            logger.exception("Scheduler shutdown failed")
        db.close()
        logger.info("Worker stopped")


if __name__ == "__main__":
    raise SystemExit(main())