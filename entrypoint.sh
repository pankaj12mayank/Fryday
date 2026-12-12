#!/bin/sh
set -eu

ROLE="${1:-app}"
if [ "$#" -gt 0 ]; then
  shift
fi

# If started as root, ensure mounted volume dirs are writable by app and drop privileges.
if [ "$(id -u)" = "0" ]; then
  mkdir -p /app/uploads /app/backups /app/logs
  chown -R app:app /app/uploads /app/backups /app/logs || true
  if command -v gosu >/dev/null 2>&1; then
    exec gosu app "$0" "$ROLE" "$@"
  fi
fi

echo "Waiting for PostgreSQL to accept connections..."
python - <<'PY'
import os, time
from sqlalchemy import create_engine, text

db_url = os.environ.get("DATABASE_URL")
for i in range(60):
    try:
        eng = create_engine(db_url, pool_pre_ping=True)
        with eng.connect() as conn:
            conn.execute(text("SELECT 1"))
        print("PostgreSQL is ready.")
        break
    except Exception as exc:
        print(f"DB not ready ({i+1}/60): {exc}")
        time.sleep(2)
else:
    raise SystemExit("Database did not become ready in time.")
PY

run_migrations() {
  if [ "${RUN_MIGRATIONS:-true}" = "true" ] || [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
    echo "Running Alembic database migrations..."
    alembic upgrade head
  else
    echo "Skipping Alembic migrations (RUN_MIGRATIONS=${RUN_MIGRATIONS:-})."
  fi
}

case "$ROLE" in
  app)
    run_migrations
    echo "Starting Fryday Uvicorn server..."
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-127.0.0.1}" "$@"
    ;;
  worker)
    echo "Starting Fryday worker..."
    exec python scripts/worker.py "$@"
    ;;
  backup)
    run_migrations
    echo "Running one-shot backup..."
    exec python scripts/backup_db.py "$@"
    ;;
  *)
    exec "$ROLE" "$@"
    ;;
esac
