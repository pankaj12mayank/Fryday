"""AI provider configuration (max 5, round robin) and Smart Assist queries."""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_roles
from app.core.secrets import decrypt_secret
from app.models.ai import AiProvider
from app.models.user import User
from app.services import ai_provider_service
from app.services.ai_provider_service import (
    ask_smart_assist,
    create_provider,
    delete_provider,
    list_providers,
    serialize_provider,
    update_provider,
)

router = APIRouter(prefix="/ai", tags=["AI Providers & Smart Assist"])

MASKED_KEY = "••••••••"


class ProviderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    base_url: str = Field(min_length=8, max_length=500)
    api_key: str = Field(min_length=4, max_length=4096)
    model: str = Field(min_length=1, max_length=160)
    is_active: bool = True


class ProviderUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=4096)
    model: str | None = Field(default=None, max_length=160)
    is_active: bool | None = None


class ProviderProbe(BaseModel):
    base_url: str = Field(min_length=8, max_length=500)
    api_key: str | None = None
    provider_id: int | None = None
    model: str | None = None


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


def _resolve_api_key(db: Session, payload: ProviderProbe) -> str:
    if payload.api_key and payload.api_key.strip() and payload.api_key.strip() != MASKED_KEY:
        return payload.api_key.strip()
    if payload.provider_id:
        provider = db.get(AiProvider, payload.provider_id)
        if provider:
            stored = decrypt_secret(provider.api_key_encrypted)
            if stored:
                return stored
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="API key is required.")


@router.get("/providers")
def get_providers(
    current_user: User = Depends(require_roles("super_admin", "project_manager", "hr")),
    db: Session = Depends(get_db),
):
    """Configured providers with masked keys (the raw key is never returned)."""
    providers = list_providers(db)
    return {
        "providers": [serialize_provider(p) for p in providers],
        "max_providers": 5,
        "active_count": sum(1 for p in providers if p.is_active),
    }


@router.post("/providers", status_code=status.HTTP_201_CREATED)
def add_provider(
    payload: ProviderCreate,
    current_user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    try:
        provider = create_provider(
            db,
            name=payload.name,
            base_url=payload.base_url,
            api_key=payload.api_key,
            model=payload.model,
            is_active=payload.is_active,
            user=current_user,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return serialize_provider(provider)


@router.patch("/providers/{provider_id}")
def edit_provider(
    provider_id: int,
    payload: ProviderUpdate,
    current_user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    provider = db.get(AiProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI provider not found.")
    try:
        provider = update_provider(
            db,
            provider,
            name=payload.name,
            base_url=payload.base_url,
            api_key=payload.api_key,
            model=payload.model,
            is_active=payload.is_active,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return serialize_provider(provider)


@router.delete("/providers/{provider_id}")
def remove_provider(
    provider_id: int,
    current_user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    provider = db.get(AiProvider, provider_id)
    if provider is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI provider not found.")
    delete_provider(db, provider)
    return {"message": "AI provider deleted."}


@router.post("/providers/fetch-models")
def get_models(
    payload: ProviderProbe,
    current_user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    api_key = _resolve_api_key(db, payload)
    try:
        models = ai_provider_service.fetch_models(payload.base_url, api_key)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {"models": models}


@router.post("/providers/test")
def test_provider_endpoint(
    payload: ProviderProbe,
    current_user: User = Depends(require_roles("super_admin")),
    db: Session = Depends(get_db),
):
    api_key = _resolve_api_key(db, payload)
    try:
        return ai_provider_service.test_provider(payload.base_url, api_key, payload.model)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/ask")
def ask(
    payload: AskRequest,
    current_user: User = Depends(require_roles("super_admin", "project_manager", "hr")),
    db: Session = Depends(get_db),
):
    """Ask Fryday; the next active provider is used in round-robin order."""
    try:
        return ask_smart_assist(db, current_user, payload.question)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
