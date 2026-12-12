"""Challenge, XP, streak, leaderboard, season history and kudos endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.user import User
from app.services.challenge_service import (
    compute_leaderboard,
    create_kudos,
    get_calendar,
    get_my_summary,
    get_season_history,
    kudos_recipients,
    list_kudos,
    refresh_user,
)
from app.services.notification_service import notify
from app.services.settings_service import get_bool_setting, get_settings_map

router = APIRouter(prefix="/challenges", tags=["Challenges"])


class KudosCreate(BaseModel):
    to_user_id: int
    message: str = Field(min_length=2, max_length=280)
    category: str = "great_work"


@router.get("/me")
def my_challenges(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Current user's XP, level, streak, missions and badges (lazily refreshed)."""
    refresh_user(db, current_user)
    return get_my_summary(db, current_user)


@router.get("/leaderboard")
def leaderboard(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Team/department weekly leaderboard (no individual ranking)."""
    smap = get_settings_map(db)
    if not get_bool_setting(smap, "challenge_leaderboard_enabled", True):
        return {"enabled": False, "teams": []}
    data = compute_leaderboard(db, user=current_user)
    data["enabled"] = True
    return data


@router.get("/calendar")
def calendar(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Resolved working days, holidays and excused days for the current user."""
    return get_calendar(db, current_user, month)


@router.get("/seasons")
def seasons(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Monthly XP / mission / badge archive."""
    return get_season_history(db, current_user)


@router.get("/kudos/recipients")
def kudos_people(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """People the current user may recognise (scope-aware)."""
    return kudos_recipients(db, current_user)


@router.get("/kudos")
def kudos_list(
    box: str = Query(default="received", pattern="^(received|sent)$"),
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Kudos received or sent by the current user."""
    return list_kudos(db, current_user, box=box, limit=limit)


@router.post("/kudos", status_code=status.HTTP_201_CREATED)
def send_kudos(
    payload: KudosCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Send peer recognition; the recipient earns a small XP bonus."""
    try:
        kudos = create_kudos(db, current_user, payload.to_user_id, payload.message, payload.category)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    notify(
        db,
        kudos.to_user_id,
        "Kudos received",
        f"{current_user.full_name} sent you kudos: {kudos.message}",
        category="kudos",
        link_view="today",
    )
    db.commit()
    return {
        "id": kudos.id,
        "from_user_id": kudos.from_user_id,
        "to_user_id": kudos.to_user_id,
        "message": kudos.message,
        "category": kudos.category,
        "created_at": kudos.created_at.isoformat(),
    }
