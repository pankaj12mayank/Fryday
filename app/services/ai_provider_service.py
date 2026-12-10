"""AI provider pool for Smart Assist: encrypted keys, max 5, round-robin."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.core.scoping import scoped_employee_ids
from app.core.secrets import decrypt_secret, encrypt_secret, mask_secret
from app.models.ai import AiProvider
from app.models.employee import Employee
from app.models.evaluation import DailyPerformanceRecord
from app.models.operations import Blocker
from app.models.task import Task
from app.models.user import User
from app.services.business_day_service import today_in_org_timezone
from app.services.settings_service import get_bool_setting, get_settings_map

MAX_PROVIDERS = 5
MASKED_KEY = "••••••••"


# ---------------------------------------------------------------- serialization


def _masked_key(provider: AiProvider) -> str:
    plain = decrypt_secret(provider.api_key_encrypted)
    return mask_secret(plain) if plain else ""


def serialize_provider(provider: AiProvider) -> dict:
    return {
        "id": provider.id,
        "name": provider.name,
        "base_url": provider.base_url,
        "model": provider.model,
        "is_active": provider.is_active,
        "sort_order": provider.sort_order,
        "api_key_masked": _masked_key(provider),
        "has_api_key": bool(provider.api_key_encrypted),
        "last_used_at": provider.last_used_at.isoformat() if provider.last_used_at else None,
    }


def list_providers(db: Session) -> list[AiProvider]:
    return db.query(AiProvider).order_by(AiProvider.sort_order, AiProvider.id).all()


# ---------------------------------------------------------------- CRUD


def _clean_base_url(base_url: str) -> str:
    value = (base_url or "").strip().rstrip("/")
    if not value.startswith(("http://", "https://")):
        raise ValueError("Base URL must start with http:// or https://")
    return value


def _validate_required(name: str, base_url: str, model: str) -> tuple[str, str, str]:
    clean_name = (name or "").strip()
    clean_model = (model or "").strip()
    if not clean_name:
        raise ValueError("Provider name is required.")
    if not clean_model:
        raise ValueError("Model is required.")
    return clean_name, _clean_base_url(base_url), clean_model


def create_provider(
    db: Session,
    *,
    name: str,
    base_url: str,
    api_key: str,
    model: str,
    is_active: bool = True,
    user: User | None = None,
) -> AiProvider:
    if db.query(func.count(AiProvider.id)).scalar() >= MAX_PROVIDERS:
        raise ValueError(f"Maximum {MAX_PROVIDERS} providers are allowed.")
    clean_name, clean_url, clean_model = _validate_required(name, base_url, model)
    if not (api_key or "").strip():
        raise ValueError("API key is required.")
    if db.query(AiProvider).filter(AiProvider.name == clean_name).first():
        raise ValueError("A provider with this name already exists.")
    max_order = db.query(func.coalesce(func.max(AiProvider.sort_order), 0)).scalar() or 0
    provider = AiProvider(
        name=clean_name,
        base_url=clean_url,
        api_key_encrypted=encrypt_secret(api_key.strip()),
        model=clean_model,
        is_active=is_active,
        sort_order=int(max_order) + 1,
        created_by=user.id if user else None,
    )
    db.add(provider)
    db.commit()
    db.refresh(provider)
    return provider


def update_provider(
    db: Session,
    provider: AiProvider,
    *,
    name: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    is_active: bool | None = None,
) -> AiProvider:
    if name is not None:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Provider name cannot be empty.")
        duplicate = db.query(AiProvider).filter(AiProvider.name == clean_name, AiProvider.id != provider.id).first()
        if duplicate:
            raise ValueError("A provider with this name already exists.")
        provider.name = clean_name
    if base_url is not None:
        provider.base_url = _clean_base_url(base_url)
    if model is not None:
        clean_model = model.strip()
        if not clean_model:
            raise ValueError("Model cannot be empty.")
        provider.model = clean_model
    if api_key is not None and api_key.strip() and api_key.strip() != MASKED_KEY:
        provider.api_key_encrypted = encrypt_secret(api_key.strip())
    if is_active is not None:
        provider.is_active = is_active
    db.commit()
    db.refresh(provider)
    return provider


def delete_provider(db: Session, provider: AiProvider) -> None:
    db.delete(provider)
    db.commit()


# ---------------------------------------------------------------- connectivity


def fetch_models(base_url: str, api_key: str) -> list[str]:
    """Fetch the model list from an OpenAI-compatible ``/models`` endpoint."""
    url = _clean_base_url(base_url) + "/models"
    if not (api_key or "").strip():
        raise ValueError("API key is required to fetch models.")
    try:
        with httpx.Client(timeout=15) as client:
            response = client.get(url, headers={"Authorization": f"Bearer {api_key.strip()}"})
    except httpx.HTTPError as exc:
        raise ValueError(f"Could not reach provider: {exc}") from exc
    if response.status_code >= 400:
        detail = response.text[:200] if response.text else response.reason_phrase
        raise ValueError(f"Provider returned {response.status_code}: {detail}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise ValueError("Provider did not return JSON.") from exc
    raw = payload.get("data") or payload.get("models") or [] if isinstance(payload, dict) else payload
    models: set[str] = set()
    for item in raw or []:
        if isinstance(item, str):
            models.add(item)
        elif isinstance(item, dict):
            model_id = item.get("id") or item.get("name")
            if model_id:
                models.add(str(model_id))
    return sorted(models)


def test_provider(base_url: str, api_key: str, model: str | None = None) -> dict:
    """Validate URL + key by listing models (and optionally checking the model)."""
    models = fetch_models(base_url, api_key)
    if model and models and model not in models:
        return {
            "success": False,
            "message": f"Connected, but model '{model}' was not found. Available: {', '.join(models[:5])}{'…' if len(models) > 5 else ''}",
            "models": models,
        }
    if not models:
        return {"success": True, "message": "Connected. Provider returned no models.", "models": []}
    return {"success": True, "message": f"Connected to provider. {len(models)} model(s) available.", "models": models}


# ---------------------------------------------------------------- round robin


def get_next_provider(db: Session) -> AiProvider | None:
    """Pick the least-recently-used active provider (stable round robin)."""
    provider = (
        db.query(AiProvider)
        .filter(AiProvider.is_active.is_(True))
        .order_by(
            case((AiProvider.last_used_at.is_(None), 0), else_=1),
            AiProvider.last_used_at.asc(),
            AiProvider.id.asc(),
        )
        .first()
    )
    if provider is not None:
        provider.last_used_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(provider)
    return provider


# ---------------------------------------------------------------- Smart Assist


def _chat_completion(base_url: str, api_key: str, model: str, messages: list[dict]) -> str:
    url = base_url.rstrip("/") + "/chat/completions"
    try:
        with httpx.Client(timeout=30) as client:
            response = client.post(
                url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": model, "messages": messages, "temperature": 0.2, "max_tokens": 300},
            )
    except httpx.HTTPError as exc:
        raise ValueError(f"Could not reach AI provider: {exc}") from exc
    if response.status_code >= 400:
        raise ValueError(f"AI provider error {response.status_code}: {response.text[:200]}")
    try:
        return str(response.json()["choices"][0]["message"]["content"]).strip()
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValueError("AI provider returned an unexpected response.") from exc


def _safe_context(db: Session, user: User) -> str:
    """Aggregate-only context (no names, emails or free text) for the LLM."""
    smap = get_settings_map(db)
    today = today_in_org_timezone(smap)
    allowed = scoped_employee_ids(db, user)

    emp_q = db.query(Employee)
    task_q = db.query(Task)
    blocker_q = db.query(Blocker)
    daily_q = db.query(DailyPerformanceRecord).filter(DailyPerformanceRecord.record_date == today)
    if allowed is not None:
        ids = allowed or {-1}
        emp_q = emp_q.filter(Employee.id.in_(ids))
        task_q = task_q.filter(Task.employee_id.in_(ids))
        blocker_q = blocker_q.filter(Blocker.employee_id.in_(ids))
        daily_q = daily_q.filter(DailyPerformanceRecord.employee_id.in_(ids))

    open_tasks = task_q.filter(Task.status.in_(("backlog", "in_progress", "in_review", "blocked"))).count()
    overdue_tasks = task_q.filter(
        Task.due_date.isnot(None),
        Task.due_date < today,
        Task.status.notin_(("completed", "cancelled")),
    ).count()
    open_blockers = blocker_q.filter(Blocker.status.in_(("open", "in_progress", "escalated"))).count()
    pending_daily = daily_q.filter(
        (DailyPerformanceRecord.hr_approval_status == "pending")
        | (DailyPerformanceRecord.pmo_approval_status == "pending")
    ).count()
    return (
        f"Date: {today.isoformat()}\n"
        f"Employees in scope: {emp_q.count()}\n"
        f"Open tasks: {open_tasks}\n"
        f"Overdue tasks: {overdue_tasks}\n"
        f"Open blockers: {open_blockers}\n"
        f"Daily records pending approval: {pending_daily}\n"
        f"Caller role: {user.role}"
    )


def ask_smart_assist(db: Session, user: User, question: str) -> dict:
    """Answer a question with the next provider in the round-robin pool."""
    smap = get_settings_map(db)
    if not get_bool_setting(smap, "smart_assist_enabled", False):
        raise ValueError("Smart Assist is disabled. Enable it in Config Center → Smart Assist.")
    text = (question or "").strip()
    if len(text) < 3:
        raise ValueError("Please ask a longer question.")
    provider = get_next_provider(db)
    if provider is None:
        raise ValueError("No active AI provider configured yet.")
    api_key = decrypt_secret(provider.api_key_encrypted)
    if not api_key:
        raise ValueError("Provider API key is missing or could not be decrypted.")

    messages = [
        {
            "role": "system",
            "content": (
                "You are Fryday Smart Assist for an HR/PMO operations platform. "
                "Answer briefly (max 5 sentences) using only the aggregate context provided. "
                "Never invent employee names, never claim to have changed data, and never execute actions. "
                "If the answer is not in the context, say you do not have that data."
            ),
        },
        {"role": "user", "content": f"Aggregate context:\n{_safe_context(db, user)}\n\nQuestion: {text}"},
    ]
    answer = _chat_completion(provider.base_url, api_key, provider.model, messages)
    return {"answer": answer, "provider": provider.name, "model": provider.model}
