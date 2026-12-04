"""Authentication, server-side session management, CSRF issuance, and user RBAC endpoints."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import (
    ACCESS_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    create_access_token,
    generate_csrf_token,
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
)
from app.models.employee import Employee
from app.models.user import VALID_ROLES, User, UserSession
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    SessionOut,
    TokenResponse,
    UserBrief,
    UserCreate,
    UserUpdate,
)

router = APIRouter(tags=["Authentication & Users"])


def _to_user_brief(user: User, db: Session) -> UserBrief:
    from typing import cast

    from app.schemas.auth import RoleType

    emp = db.query(Employee).filter(Employee.user_id == user.id).first()
    return UserBrief(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=cast(RoleType, user.role),
        is_active=user.is_active,
        employee_id=emp.id if emp else None,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


def _set_auth_cookies(response: Response, request: Request, token: str, csrf_token: str) -> None:
    settings = get_settings()
    is_https = (
        settings.SECURE_COOKIES
        or settings.HTTPS_ENABLED
        or request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )
    max_age = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=is_https,
        samesite="lax",
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=is_https,
        samesite="lax",
        max_age=max_age,
        path="/",
    )


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        log_audit(
            db,
            action="LOGIN_FAILED",
            entity_type="user",
            details={"email": email},
            request=request,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    if not user.is_active:
        log_audit(
            db,
            action="LOGIN_BLOCKED_INACTIVE",
            entity_type="user",
            entity_id=user.id,
            user=user,
            request=request,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated.")
    if user.role not in VALID_ROLES:
        log_audit(
            db,
            action="LOGIN_BLOCKED_INVALID_ROLE",
            entity_type="user",
            entity_id=user.id,
            user=user,
            details={"role": user.role},
            request=request,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account role is no longer permitted to sign in. Contact an administrator.",
        )

    settings = get_settings()
    now = datetime.now(timezone.utc)
    jti = uuid4().hex
    csrf_token = generate_csrf_token()
    expires_at = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    sess = UserSession(
        jti=jti,
        user_id=user.id,
        csrf_token=csrf_token,
        ip_address=request.client.host if request.client else None,
        user_agent=(request.headers.get("user-agent") or "")[:250] or None,
        expires_at=expires_at,
        last_seen_at=now,
    )
    db.add(sess)
    user.last_login_at = now
    log_audit(
        db,
        action="USER_LOGIN",
        entity_type="user",
        entity_id=user.id,
        user=user,
        details={"session_jti": jti},
        request=request,
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(user_id=user.id, email=user.email, role=user.role, jti=jti)
    _set_auth_cookies(response, request, token, csrf_token)
    return TokenResponse(
        access_token=token,
        session_id=jti,
        csrf_token=csrf_token,
        user=_to_user_brief(user, db),
    )


@router.get("/auth/csrf")
def get_csrf_token(request: Request, response: Response, current_user: User = Depends(get_current_user)):
    csrf_token = getattr(request.state, "session_csrf", None) or generate_csrf_token()
    settings = get_settings()
    is_https = (
        settings.SECURE_COOKIES
        or settings.HTTPS_ENABLED
        or request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=is_https,
        samesite="lax",
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
    )
    return {"csrf_token": csrf_token}


@router.post("/auth/logout")
def logout(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    jti = getattr(request.state, "session_jti", None)
    if jti:
        sess = db.query(UserSession).filter(UserSession.jti == jti).first()
        if sess:
            sess.is_revoked = True
    log_audit(
        db,
        action="USER_LOGOUT",
        entity_type="user_session",
        entity_id=jti or str(current_user.id),
        user=current_user,
        request=request,
    )
    db.commit()
    response.delete_cookie(ACCESS_COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")
    return {"message": "Signed out and session revoked."}


@router.get("/auth/sessions", response_model=list[SessionOut])
def list_sessions(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(UserSession)
    if current_user.role == "employee":
        q = q.filter(UserSession.user_id == current_user.id)
    rows = q.order_by(UserSession.created_at.desc()).limit(100).all()
    users = {u.id: u for u in db.query(User).all()}
    current_jti = getattr(request.state, "session_jti", None)
    return [
        SessionOut(
            id=s.id,
            jti=s.jti,
            user_id=s.user_id,
            user_email=users[s.user_id].email if s.user_id in users else None,
            user_role=users[s.user_id].role if s.user_id in users else None,
            ip_address=s.ip_address,
            user_agent=s.user_agent,
            is_revoked=s.is_revoked,
            is_current=(s.jti == current_jti),
            expires_at=s.expires_at,
            last_seen_at=s.last_seen_at,
            created_at=s.created_at,
        )
        for s in rows
    ]


@router.delete("/auth/sessions/{jti}")
def revoke_session(
    jti: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sess = db.query(UserSession).filter(UserSession.jti == jti).first()
    if not sess:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    if current_user.role not in ("super_admin", "project_manager") and sess.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot revoke another user's session.")
    sess.is_revoked = True
    log_audit(
        db,
        action="REVOKE_SESSION",
        entity_type="user_session",
        entity_id=jti,
        user=current_user,
        details={"target_user_id": sess.user_id},
        request=request,
    )
    db.commit()
    return {"message": "Session revoked.", "jti": jti}


@router.get("/auth/me", response_model=UserBrief)
def get_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _to_user_brief(current_user, db)


@router.post("/auth/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect.")
    current_user.password_hash = hash_password(payload.new_password)
    # Revoke other sessions upon password change for security hygiene
    current_jti = getattr(request.state, "session_jti", None)
    for sess in db.query(UserSession).filter(UserSession.user_id == current_user.id, UserSession.is_revoked.is_(False)).all():
        if sess.jti != current_jti:
            sess.is_revoked = True
    log_audit(db, action="CHANGE_PASSWORD", entity_type="user", entity_id=current_user.id, user=current_user, request=request)
    db.commit()
    return {"message": "Password updated successfully."}


@router.get("/users", response_model=list[UserBrief])
def list_users(
    role: str | None = None,
    current_user: User = Depends(require_roles("super_admin", "project_manager", "hr")),
    db: Session = Depends(get_db),
):
    q = db.query(User).order_by(User.id.asc())
    if current_user.role == "employee":
        q = q.filter(User.id == current_user.id)
    if role:
        q = q.filter(User.role == role)
    return [_to_user_brief(u, db) for u in q.all()]


@router.post("/users", response_model=UserBrief, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    email = payload.email.lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A user with this email already exists.")

    # Role guardrails
    if payload.role not in VALID_ROLES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role.")
    if payload.role == "super_admin":
        if current_user.role != "super_admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only Super Admin can create Super Admin accounts.")
        existing_sa = db.query(User.id).filter(User.role == "super_admin").first()
        if existing_sa:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A Super Admin already exists. Only one Super Admin account is allowed.")
    if current_user.role == "project_manager" and payload.role not in {"project_manager", "hr", "employee"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Project Manager cannot assign this role.")

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=payload.is_active,
    )
    db.add(user)
    db.flush()

    if payload.employee_id is not None:
        emp = db.get(Employee, payload.employee_id)
        if not emp:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked employee not found.")
        emp.user_id = user.id

    log_audit(
        db,
        action="CREATE_USER",
        entity_type="user",
        entity_id=user.id,
        user=current_user,
        details={"email": user.email, "role": user.role},
        request=request,
    )
    db.commit()
    db.refresh(user)
    return _to_user_brief(user, db)


@router.patch("/users/{user_id}", response_model=UserBrief)
def update_user(
    user_id: int,
    payload: UserUpdate,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if user.role == "super_admin" and current_user.role != "super_admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only Super Admin can modify Super Admin accounts.")
    if user.id == current_user.id and payload.is_active is False:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot deactivate your own account.")

    changes: dict = {}
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
        changes["full_name"] = user.full_name
    if payload.role is not None:
        if payload.role not in VALID_ROLES:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role.")
        if payload.role == "super_admin" and current_user.role != "super_admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only Super Admin can assign Super Admin role.")
        if user.role == "super_admin" and current_user.role != "super_admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only Super Admin can modify Super Admin accounts.")
        if current_user.role == "project_manager" and payload.role not in {"project_manager", "hr", "employee"}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Project Manager cannot assign this role.")
        user.role = payload.role
        changes["role"] = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
        changes["is_active"] = payload.is_active
        if not payload.is_active:
            for sess in db.query(UserSession).filter(UserSession.user_id == user.id, UserSession.is_revoked.is_(False)).all():
                sess.is_revoked = True
    if payload.password:
        user.password_hash = hash_password(payload.password)
        changes["password_reset"] = True
        for sess in db.query(UserSession).filter(UserSession.user_id == user.id, UserSession.is_revoked.is_(False)).all():
            sess.is_revoked = True

    if payload.employee_id is not None:
        prev = db.query(Employee).filter(Employee.user_id == user.id).first()
        if prev and prev.id != payload.employee_id:
            prev.user_id = None
        if payload.employee_id > 0:
            emp = db.get(Employee, payload.employee_id)
            if not emp:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
            emp.user_id = user.id
            changes["employee_id"] = payload.employee_id

    log_audit(
        db,
        action="UPDATE_USER",
        entity_type="user",
        entity_id=user.id,
        user=current_user,
        details=changes,
        request=request,
    )
    db.commit()
    db.refresh(user)
    return _to_user_brief(user, db)


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if user.role == "super_admin" and current_user.role != "super_admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only Super Admin can delete Super Admin accounts.")
    if user.id == current_user.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete your own active account.")

    email = user.email
    db.delete(user)
    log_audit(
        db,
        action="DELETE_USER",
        entity_type="user",
        entity_id=user_id,
        user=current_user,
        details={"email": email},
        request=request,
    )
    db.commit()
    return {"message": "User deleted."}
