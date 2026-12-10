"""Tests for the AI provider pool, round-robin rotation and Smart Assist."""

import pytest

from app.core.secrets import decrypt_secret
from app.core.security import hash_password
from app.models.ai import AiProvider
from app.models.user import User
from app.services import ai_provider_service
from app.services.ai_provider_service import (
    ask_smart_assist,
    create_provider,
    get_next_provider,
)
from app.services.settings_service import set_setting
from tests.conftest import login_headers

PROVIDER_JSON = {
    "base_url": "https://api.example.com/v1",
    "model": "gpt-4o-mini",
}


def _add_user(db, email: str, role: str) -> User:
    user = User(
        email=email,
        full_name=email.split("@")[0],
        password_hash=hash_password("Password1!"),
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_provider_crud_limit_and_key_hiding(test_env):
    client, SessionLocal = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    created = []
    for i in range(5):
        res = client.post(
            "/api/ai/providers",
            headers=admin_h,
            json={**PROVIDER_JSON, "name": f"Provider {i}", "api_key": f"sk-secret-{i}"},
        )
        assert res.status_code == 201, res.text
        created.append(res.json())

    sixth = client.post(
        "/api/ai/providers",
        headers=admin_h,
        json={**PROVIDER_JSON, "name": "Provider 6", "api_key": "sk-secret-6"},
    )
    assert sixth.status_code == 400

    listed = client.get("/api/ai/providers", headers=admin_h).json()
    assert listed["max_providers"] == 5
    assert len(listed["providers"]) == 5
    assert all("sk-secret" not in p["api_key_masked"] for p in listed["providers"])
    assert all(p["has_api_key"] for p in listed["providers"])

    with SessionLocal() as db:
        row = db.query(AiProvider).filter(AiProvider.name == "Provider 0").first()
        assert row.api_key_encrypted != "sk-secret-0"
        assert decrypt_secret(row.api_key_encrypted) == "sk-secret-0"

    provider_id = created[0]["id"]
    patched = client.patch(f"/api/ai/providers/{provider_id}", headers=admin_h, json={"is_active": False})
    assert patched.status_code == 200
    assert patched.json()["is_active"] is False

    assert client.delete(f"/api/ai/providers/{provider_id}", headers=admin_h).status_code == 200
    assert len(client.get("/api/ai/providers", headers=admin_h).json()["providers"]) == 4


def test_provider_permissions(test_env):
    client, SessionLocal = test_env
    with SessionLocal() as db:
        _add_user(db, "hr-ai@co.com", "hr")
        _add_user(db, "pm-ai@co.com", "project_manager")
        _add_user(db, "emp-ai@co.com", "employee")

    hr_h = login_headers(client, "hr-ai@co.com", "Password1!")
    pm_h = login_headers(client, "pm-ai@co.com", "Password1!")
    emp_h = login_headers(client, "emp-ai@co.com", "Password1!")

    assert client.get("/api/ai/providers", headers=hr_h).status_code == 200
    assert client.post("/api/ai/providers", headers=hr_h, json={**PROVIDER_JSON, "name": "H", "api_key": "sk-1"}).status_code == 403
    assert client.get("/api/ai/providers", headers=pm_h).status_code == 200
    assert client.post("/api/ai/providers", headers=pm_h, json={**PROVIDER_JSON, "name": "P", "api_key": "sk-1"}).status_code == 403
    assert client.get("/api/ai/providers", headers=emp_h).status_code == 403


def test_fetch_models_and_test_endpoint(test_env, monkeypatch):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")
    monkeypatch.setattr(ai_provider_service, "fetch_models", lambda base, key: ["gpt-4o", "gpt-4o-mini"])

    res = client.post(
        "/api/ai/providers/fetch-models",
        headers=admin_h,
        json={"base_url": "https://api.example.com/v1", "api_key": "sk-test"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["models"] == ["gpt-4o", "gpt-4o-mini"]

    ok = client.post(
        "/api/ai/providers/test",
        headers=admin_h,
        json={"base_url": "https://api.example.com/v1", "api_key": "sk-test", "model": "gpt-4o"},
    )
    assert ok.status_code == 200 and ok.json()["success"] is True

    bad_model = client.post(
        "/api/ai/providers/test",
        headers=admin_h,
        json={"base_url": "https://api.example.com/v1", "api_key": "sk-test", "model": "unknown-model"},
    )
    assert bad_model.status_code == 200 and bad_model.json()["success"] is False

    no_key = client.post(
        "/api/ai/providers/fetch-models",
        headers=admin_h,
        json={"base_url": "https://api.example.com/v1"},
    )
    assert no_key.status_code == 400


def test_round_robin_rotation(test_env):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        admin = db.query(User).filter(User.role == "super_admin").first()
        create_provider(db, name="Alpha", base_url="https://a.example/v1", api_key="k1", model="m1", user=admin)
        create_provider(db, name="Beta", base_url="https://b.example/v1", api_key="k2", model="m2", user=admin)

        names = [get_next_provider(db).name for _ in range(3)]
        assert names == ["Alpha", "Beta", "Alpha"]

        alpha = db.query(AiProvider).filter(AiProvider.name == "Alpha").first()
        alpha.is_active = False
        db.commit()
        assert [get_next_provider(db).name for _ in range(2)] == ["Beta", "Beta"]


def test_ask_uses_round_robin_and_requires_enabled(test_env, monkeypatch):
    _, SessionLocal = test_env
    with SessionLocal() as db:
        admin = db.query(User).filter(User.role == "super_admin").first()
        create_provider(db, name="One", base_url="https://one.example/v1", api_key="k1", model="model-one", user=admin)
        create_provider(db, name="Two", base_url="https://two.example/v1", api_key="k2", model="model-two", user=admin)
        set_setting(db, "smart_assist_enabled", "true")
        monkeypatch.setattr(
            ai_provider_service,
            "_chat_completion",
            lambda base, key, model, messages: f"answer from {model}",
        )

        first = ask_smart_assist(db, admin, "What should I focus on today?")
        second = ask_smart_assist(db, admin, "What should I focus on today?")
        assert first["provider"] == "One" and first["answer"] == "answer from model-one"
        assert second["provider"] == "Two" and second["answer"] == "answer from model-two"

        set_setting(db, "smart_assist_enabled", "false")
        with pytest.raises(ValueError):
            ask_smart_assist(db, admin, "Anything to review?")


def test_settings_api_rejects_unknown_and_invalid_values(test_env):
    client, _ = test_env
    admin_h = login_headers(client, "admin@teampulse.com", "Admin@12345!")

    unknown = client.put("/api/settings", headers=admin_h, json={"settings": {"not_a_real_setting": "1"}})
    assert unknown.status_code == 400

    invalid = client.put("/api/settings", headers=admin_h, json={"settings": {"hr_weight_pct": "abc"}})
    assert invalid.status_code == 400
    assert "must be a number" in str(invalid.json()["detail"])

    # Saving the same value reports zero changes instead of a fake success.
    noop = client.put("/api/config-center/settings", headers=admin_h, json={"settings": {"late_grace_minutes": "15"}})
    assert noop.status_code == 200
    assert noop.json()["changes"] == []

    changed = client.put("/api/config-center/settings", headers=admin_h, json={"settings": {"late_grace_minutes": "20"}})
    assert changed.status_code == 200
    assert len(changed.json()["changes"]) == 1
