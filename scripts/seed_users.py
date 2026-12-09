"""Idempotent development/test user seeding for Fryday.

Creates one account per role so the full RBAC surface can be exercised:

    python scripts/seed_users.py                 # create missing users
    python scripts/seed_users.py --reset-passwords
    python scripts/seed_users.py --password 'MyStrong@123'

The script is safe to run repeatedly: existing emails are skipped unless
``--reset-passwords`` is passed. It never deletes users and does not create
employee profiles or business records.

For Docker, run it inside the app container:

    docker compose exec -T app python scripts/seed_users.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.database import SessionLocal  # noqa: E402
from app.core.security import hash_password, password_policy_violations  # noqa: E402
from app.models.user import User  # noqa: E402

DEMO_USERS = (
    {
        "email": "admin@teampulse.com",
        "full_name": "System Administrator",
        "role": "super_admin",
        "password": "Admin@12345!",
    },
    {
        "email": "hr@fryday.example.com",
        "full_name": "HR Test User",
        "role": "hr",
        "password": "Hr@12345!",
    },
    {
        "email": "pmo@fryday.example.com",
        "full_name": "PMO Test Manager",
        "role": "project_manager",
        "password": "Pmo@12345!",
    },
    {
        "email": "employee@fryday.example.com",
        "full_name": "Employee Test User",
        "role": "employee",
        "password": "Employee@12345!",
    },
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--password",
        help="Override every demo account password. Must satisfy the password policy.",
    )
    parser.add_argument(
        "--reset-passwords",
        action="store_true",
        help="Reset passwords for demo accounts that already exist.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the planned actions without writing to the database.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if args.password:
        issues = password_policy_violations(args.password)
        if issues:
            print("Password rejected: " + " ".join(issues))
            return 2

    db = SessionLocal()
    created: list[tuple[str, str]] = []
    updated: list[tuple[str, str]] = []
    skipped: list[tuple[str, str]] = []
    try:
        has_super_admin = db.query(User.id).filter(User.role == "super_admin").first() is not None

        for spec in DEMO_USERS:
            email = spec["email"].lower()
            password = args.password or spec["password"]
            existing = db.query(User).filter(User.email == email).first()

            if existing:
                if args.reset_passwords:
                    existing.password_hash = hash_password(password)
                    existing.full_name = spec["full_name"]
                    existing.role = spec["role"]
                    existing.is_active = True
                    updated.append((email, spec["role"]))
                else:
                    skipped.append((email, existing.role))
                continue

            if spec["role"] == "super_admin" and has_super_admin:
                skipped.append((email, "super_admin already exists"))
                continue

            user = User(
                email=email,
                full_name=spec["full_name"],
                password_hash=hash_password(password),
                role=spec["role"],
                is_active=True,
            )
            db.add(user)
            db.flush()
            created.append((email, spec["role"]))
            if spec["role"] == "super_admin":
                has_super_admin = True

        if args.dry_run:
            db.rollback()
            print("DRY RUN - no changes committed")
        else:
            db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        print(f"Seeding failed: {exc}")
        return 1
    finally:
        db.close()

    print("Created:")
    for email, role in created or [("(none)", "")]:
        print(f"  {email} [{role}]")
    print("Updated:")
    for email, role in updated or [("(none)", "")]:
        print(f"  {email} [{role}]")
    print("Skipped:")
    for email, role in skipped or [("(none)", "")]:
        print(f"  {email} [{role}]")

    if created or updated:
        print("\nUse these accounts for local testing only. Rotate or remove them before production.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
