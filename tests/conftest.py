"""Pytest fixtures for Fryday API and service tests."""

import os
from pathlib import Path
import sys
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.core.rate_limit import reset_rate_limits  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.settings_service import ensure_defaults  # noqa: E402


@pytest.fixture()
def test_env(tmp_path, monkeypatch):
    reset_rate_limits()
    db_file = tmp_path / "test_Fryday.db"
    upload_dir = tmp_path / "uploads"
    backup_dir = tmp_path / "backups"
    upload_dir.mkdir(parents=True, exist_ok=True)
    backup_dir.mkdir(parents=True, exist_ok=True)

    # TEST_DATABASE_URL lets CI (and maintainers) run the suite against the same
    # PostgreSQL engine used in production. Without it, tests use temporary SQLite.
    test_db_url = os.getenv("TEST_DATABASE_URL")
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("BACKUP_DIR", str(backup_dir))
    monkeypatch.setenv("INITIAL_ADMIN_EMAIL", "admin@teampulse.com")
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", "Admin@12345!")
    # Keep the auth rate limiter from leaking between tests (dedicated unit tests cover it).
    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MINUTE", "1000")

    if test_db_url:
        db_url = test_db_url
        engine = create_engine(db_url, pool_pre_ping=True, future=True)
    else:
        db_url = f"sqlite:///{db_file}"
        engine = create_engine(
            db_url,
            connect_args={"check_same_thread": False},
            future=True,
        )
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()

    # Start from a clean schema so stale rows from a previous run cannot leak in.
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with TestingSessionLocal() as db:
        ensure_defaults(db)

    app = create_app()

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as client:
        yield client, TestingSessionLocal

    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    get_settings.cache_clear()


def login_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def create_pm_project(
    client: TestClient,
    pm_headers: dict[str, str],
    employee_ids: list[int],
    *,
    code: str = "PMPRJ",
    name: str = "PM Project",
    allocation_pct: float = 100.0,
) -> dict:
    """Give a project_manager an owned project with the listed employees assigned.

    Project scoping only exposes employees that are actively assigned to a
    project the PM owns or manages, so tests that exercise PM write access must
    establish that relationship first.
    """
    res = client.post(
        "/api/projects",
        headers=pm_headers,
        json={"project_code": code, "name": name},
    )
    assert res.status_code == 201, res.text
    project = res.json()
    for emp_id in employee_ids:
        assign = client.post(
            f"/api/projects/{project['id']}/assignments",
            headers=pm_headers,
            json={"employee_id": emp_id, "allocation_pct": allocation_pct},
        )
        assert assign.status_code == 201, assign.text
    return project
