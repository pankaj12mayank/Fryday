"""Authentication, server-side session management, CSRF issuance, and user RBAC endpoints."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.audit import log_audit
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import check_rate_limit
from app.core.scoping import ensure_employee_access
from app.core.security import (
    ACCESS_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    create_2fa_challenge_token,
    create_access_token,
    create_password_reset_token,
    decode_2fa_challenge_token,
    decode_password_reset_token,
    ensure_password_policy,
    generate_csrf_token,
    get_current_user,
    hash_password,
    password_reset_fingerprint,
    request_is_https,
    require_roles,
    verify_password,
)
from app.core.totp import generate_totp_secret, provisioning_uri, verify_totp
from app.models.employee import Employee
from app.models.user import VALID_ROLES, User, UserSession
from app.services.challenge_service import record_repeatable_event
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    InviteUserRequest,
    InviteUserResponse,
    JoinCompleteRequest,
    JoinInfo,
    LoginRequest,
    NewPasswordRequest,
    ResetPasswordRequest,
    SessionOut,
    SetupAdminRequest,
    TokenResponse,
    TwoFactorCodeRequest,
    TwoFactorDisableRequest,
    TwoFactorLoginRequest,
    TwoFactorSetupResponse,
    TwoFactorStatus,
    UserBrief,
    UserCreate,
    UserUpdate,
)
from app.services.email_service import send_email
from app.services.settings_service import SecurityPolicy, get_security_policy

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
        must_change_password=bool(user.must_change_password),
        employee_id=emp.id if emp else None,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


def _set_auth_cookies(
    response: Response,
    request: Request,
    token: str,
    csrf_token: str,
    max_age: int | None = None,
) -> None:
    settings = get_settings()
    is_https = request_is_https(request)
    cookie_max_age = max_age if max_age is not None else settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=token,
        httponly=True,
        secure=is_https,
        samesite="lax",
        max_age=cookie_max_age,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        secure=is_https,
        samesite="lax",
        max_age=cookie_max_age,
        path="/",
    )


# Used to keep failed-login timing consistent for unknown accounts.
_DUMMY_PASSWORD_HASH = "$2b$12$XSsFeifihiFquD8ZQWQSGuLBM8T0h9K.JPuKG1l/HbFVQTORD1ht6"


def _aware_utc(value: datetime | None) -> datetime | None:
    """Treat naive timestamps (e.g. SQLite) as UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _lockout_remaining(user: User) -> int:
    locked_until = _aware_utc(user.locked_until)
    if not locked_until:
        return 0
    return max(0, int((locked_until - _now_utc()).total_seconds()) + 1)


def _raise_locked(user: User) -> None:
    remaining = _lockout_remaining(user)
    raise HTTPException(
        status_code=status.HTTP_423_LOCKED,
        detail=f"Account is temporarily locked due to repeated failed sign-in attempts. Try again in {max(1, remaining // 60)} minute(s).",
        headers={"Retry-After": str(remaining)},
    )


def _record_failed_attempt(
    db: Session,
    user: User,
    request: Request,
    policy: SecurityPolicy,
    *,
    stage: str = "password",
) -> bool:
    """Increment the failure counter and lock the account when the limit is hit.

    Returns True when the account is now locked.
    """
    user.failed_login_attempts = int(user.failed_login_attempts or 0) + 1
    locked = user.failed_login_attempts >= policy.max_login_attempts
    if locked:
        user.locked_until = _now_utc() + timedelta(minutes=policy.lockout_duration_minutes)
        user.failed_login_attempts = 0
    log_audit(
        db,
        action="ACCOUNT_LOCKED" if locked else "LOGIN_FAILED",
        entity_type="user",
        entity_id=user.id,
        user=user,
        details={
            "email": user.email,
            "stage": stage,
            "attempt": user.failed_login_attempts,
            "max_attempts": policy.max_login_attempts,
            "locked_until": user.locked_until.isoformat() if user.locked_until else None,
        },
        request=request,
    )
    db.commit()
    return locked


def _guard_role_assignment(db: Session, current_user: User, role: str) -> None:
    """Shared role guardrails for creating and inviting accounts."""
    if role not in VALID_ROLES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role.")
    if role == "super_admin":
        if current_user.role != "super_admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only Super Admin can create Super Admin accounts.")
        if db.query(User.id).filter(User.role == "super_admin").first():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A Super Admin already exists. Only one Super Admin account is allowed.")
    if current_user.role == "project_manager" and role != "employee":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Project Manager can only create Employee accounts.")


def _hash_invite_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _pending_invite(db: Session, token: str) -> User:
    """Resolve a one-time join token to its invited account."""
    raw = (token or "").strip()
    if len(raw) < 20:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This invite link is invalid.")
    user = db.query(User).filter(User.invite_token_hash == _hash_invite_token(raw)).first()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This invite link is invalid or has already been used.",
        )
    expires_at = _aware_utc(user.invite_expires_at)
    if expires_at and expires_at < _now_utc():
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="This invite link has expired. Ask your administrator for a new one.",
        )
    return user


def _complete_login(
    user: User,
    request: Request,
    response: Response,
    db: Session,
    policy: SecurityPolicy,
    *,
    method: str,
) -> TokenResponse:
    """Create a tracked server-side session and return auth cookies + token."""
    now = _now_utc()
    jti = uuid4().hex
    csrf_token = generate_csrf_token()
    expires_at = now + timedelta(minutes=policy.session_timeout_minutes)

    db.add(
        UserSession(
            jti=jti,
            user_id=user.id,
            csrf_token=csrf_token,
            ip_address=request.client.host if request.client else None,
            user_agent=(request.headers.get("user-agent") or "")[:250] or None,
            expires_at=expires_at,
            last_seen_at=now,
        )
    )
    user.last_login_at = now
    user.failed_login_attempts = 0
    user.locked_until = None
    log_audit(
        db,
        action="USER_LOGIN",
        entity_type="user",
        entity_id=user.id,
        user=user,
        details={"session_jti": jti, "auth_method": method},
        request=request,
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(
        user_id=user.id,
        email=user.email,
        role=user.role,
        jti=jti,
        expires_delta=timedelta(minutes=policy.session_timeout_minutes),
    )
    _set_auth_cookies(response, request, token, csrf_token, max_age=policy.session_timeout_minutes * 60)
    return TokenResponse(
        access_token=token,
        session_id=jti,
        csrf_token=csrf_token,
        user=_to_user_brief(user, db),
    )


@router.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    check_rate_limit(request, "login")
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()
    policy = get_security_policy(db)

    if user is not None:
        remaining = _lockout_remaining(user)
        if remaining > 0:
            log_audit(
                db,
                action="LOGIN_BLOCKED_LOCKED",
                entity_type="user",
                entity_id=user.id,
                user=user,
                details={"email": email, "retry_after_seconds": remaining},
                request=request,
            )
            db.commit()
            _raise_locked(user)
        if _aware_utc(user.locked_until) is not None:
            # Lockout window elapsed — clear it before evaluating the password.
            user.locked_until = None
            user.failed_login_attempts = 0
            db.commit()

    if not user:
        # Constant-ish work factor so unknown emails cannot be probed by timing.
        verify_password(payload.password, _DUMMY_PASSWORD_HASH)
        log_audit(
            db,
            action="LOGIN_FAILED",
            entity_type="user",
            details={"email": email, "reason": "unknown_account"},
            request=request,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    if not verify_password(payload.password, user.password_hash):
        locked = _record_failed_attempt(db, user, request, policy)
        if locked:
            _raise_locked(user)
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

    # Password is valid. If 2FA is enabled, require a second step.
    if user.totp_enabled:
        challenge = create_2fa_challenge_token(user)
        log_audit(
            db,
            action="LOGIN_2FA_CHALLENGE",
            entity_type="user",
            entity_id=user.id,
            user=user,
            request=request,
        )
        db.commit()
        return TokenResponse(
            requires_2fa=True,
            challenge_token=challenge,
            user=_to_user_brief(user, db),
        )

    # Global policy: require 2FA for staff accounts. Super Admin keeps a
    # bootstrap escape hatch so the workspace cannot be permanently locked out.
    if policy.require_2fa and user.role != "super_admin":
        log_audit(
            db,
            action="LOGIN_BLOCKED_2FA_REQUIRED",
            entity_type="user",
            entity_id=user.id,
            user=user,
            details={"email": email},
            request=request,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Two-factor authentication is required for this workspace. Enable it from Config Center → Security before signing in, or contact your Super Admin.",
        )

    return _complete_login(user, request, response, db, policy, method="password")


@router.get("/setup/status")
def setup_status(db: Session = Depends(get_db)):
    """Whether this workspace still needs its first admin account."""
    return {"needs_setup": db.query(User.id).first() is None}


@router.post("/setup/admin", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def setup_admin(
    payload: SetupAdminRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """First-run registration: create the workspace Super Admin and sign in.

    Only allowed while the workspace has no accounts at all, so it cannot be
    used to add another admin later.
    """
    check_rate_limit(request, "setup", limit=5)
    client_host = (request.client.host if request.client else "") or ""
    if client_host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Workspace setup must be completed on the computer that hosts the workspace.",
        )
    if db.query(User.id).first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This workspace is already set up. Sign in instead.")

    policy = get_security_policy(db)
    ensure_password_policy(payload.password, min_length=policy.password_min_length)
    user = User(
        email=str(payload.email).lower().strip(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role="super_admin",
        is_active=True,
        must_change_password=False,
    )
    db.add(user)
    db.flush()
    log_audit(
        db,
        action="WORKSPACE_SETUP",
        entity_type="user",
        entity_id=user.id,
        user=user,
        details={"email": user.email},
        request=request,
    )
    return _complete_login(user, request, response, db, policy, method="setup")


@router.post("/auth/set-password")
def set_pending_password(
    payload: NewPasswordRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Complete a forced password change for an invited/temporary account."""
    if not current_user.must_change_password:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No password change is pending for this account.")
    if verify_password(payload.new_password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Choose a password different from the temporary one.")
    policy = get_security_policy(db)
    ensure_password_policy(payload.new_password, min_length=policy.password_min_length)
    current_user.password_hash = hash_password(payload.new_password)
    current_user.must_change_password = False
    current_jti = getattr(request.state, "session_jti", None)
    for sess in db.query(UserSession).filter(UserSession.user_id == current_user.id, UserSession.is_revoked.is_(False)).all():
        if sess.jti != current_jti:
            sess.is_revoked = True
    log_audit(db, action="INITIAL_PASSWORD_SET", entity_type="user", entity_id=current_user.id, user=current_user, request=request)
    db.commit()
    return {"message": "Password updated. Welcome to Fryday."}


@router.post("/auth/2fa/login", response_model=TokenResponse)
def two_factor_login(
    payload: TwoFactorLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Complete a login that was paused for TOTP verification."""
    check_rate_limit(request, "2fa")
    try:
        claims = decode_2fa_challenge_token(payload.challenge_token)
    except Exception as exc:  # noqa: BLE001 - invalid/expired challenge must be uniform
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Two-factor challenge expired. Sign in again.",
        ) from exc

    email = str(claims.get("sub") or "").lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not user.is_active or not user.totp_enabled or not user.totp_secret:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Two-factor session is no longer valid.")

    policy = get_security_policy(db)
    remaining = _lockout_remaining(user)
    if remaining > 0:
        _raise_locked(user)

    if not verify_totp(user.totp_secret, payload.code):
        locked = _record_failed_attempt(db, user, request, policy, stage="totp")
        if locked:
            _raise_locked(user)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid verification code.")

    return _complete_login(user, request, response, db, policy, method="totp")


@router.get("/auth/2fa/status", response_model=TwoFactorStatus)
def two_factor_status(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    policy = get_security_policy(db)
    return TwoFactorStatus(enabled=current_user.totp_enabled, required=policy.require_2fa)


@router.post("/auth/2fa/setup", response_model=TwoFactorSetupResponse)
def two_factor_setup(request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Generate a new TOTP secret. 2FA becomes active only after code verification."""
    secret = generate_totp_secret()
    current_user.totp_secret = secret
    current_user.totp_enabled = False
    log_audit(
        db,
        action="2FA_SETUP_STARTED",
        entity_type="user",
        entity_id=current_user.id,
        user=current_user,
        request=request,
    )
    db.commit()
    return TwoFactorSetupResponse(
        secret=secret,
        otpauth_uri=provisioning_uri(secret, current_user.email),
    )


@router.post("/auth/2fa/enable")
def two_factor_enable(
    payload: TwoFactorCodeRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not current_user.totp_secret:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Start 2FA setup before verifying a code.")
    if not verify_totp(current_user.totp_secret, payload.code):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid verification code. Check your authenticator app and try again.")
    current_user.totp_enabled = True
    log_audit(
        db,
        action="2FA_ENABLED",
        entity_type="user",
        entity_id=current_user.id,
        user=current_user,
        request=request,
    )
    db.commit()
    return {"message": "Two-factor authentication enabled."}


@router.post("/auth/2fa/disable")
def two_factor_disable(
    payload: TwoFactorDisableRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Password is incorrect.")
    current_user.totp_enabled = False
    current_user.totp_secret = None
    log_audit(
        db,
        action="2FA_DISABLED",
        entity_type="user",
        entity_id=current_user.id,
        user=current_user,
        request=request,
    )
    db.commit()
    return {"message": "Two-factor authentication disabled."}


@router.get("/auth/csrf")
def get_csrf_token(request: Request, response: Response, current_user: User = Depends(get_current_user)):
    csrf_token = getattr(request.state, "session_csrf", None) or generate_csrf_token()
    settings = get_settings()
    is_https = request_is_https(request)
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
    # Cross-user session metadata (IP, user agent, JTI) is Super Admin only.
    if current_user.role != "super_admin":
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
    if current_user.role != "super_admin" and sess.user_id != current_user.id:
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
    policy = get_security_policy(db)
    ensure_password_policy(payload.new_password, min_length=policy.password_min_length)
    current_user.password_hash = hash_password(payload.new_password)
    current_user.must_change_password = False
    # Revoke other sessions upon password change for security hygiene
    current_jti = getattr(request.state, "session_jti", None)
    for sess in db.query(UserSession).filter(UserSession.user_id == current_user.id, UserSession.is_revoked.is_(False)).all():
        if sess.jti != current_jti:
            sess.is_revoked = True
    log_audit(db, action="CHANGE_PASSWORD", entity_type="user", entity_id=current_user.id, user=current_user, request=request)
    db.commit()
    return {"message": "Password updated successfully."}


@router.post("/auth/forgot-password")
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Email a single-use reset link. The response is always generic (no account enumeration)."""
    check_rate_limit(request, "forgot")
    generic = {"message": "If an active account exists for this email, a reset link has been sent."}
    user = db.query(User).filter(User.email == payload.email, User.is_active.is_(True)).first()
    if not user:
        return generic

    token = create_password_reset_token(user)
    settings = get_settings()
    # Never build the reset link from the client-controlled Host header when a
    # canonical address is configured.
    base = (settings.APP_BASE_URL or "").rstrip("/") or str(request.base_url).rstrip("/")
    link = f"{base}/?reset={quote(token)}"
    html = (
        f"<p>Hello {user.full_name},</p>"
        "<p>Use the link below to reset your Fryday password. It expires in 30 minutes and works once.</p>"
        f'<p><a href="{link}">Reset password</a></p>'
        "<p>If you did not request this, you can ignore this email.</p>"
    )
    sent = False
    reason: str | None = None
    try:
        result = send_email(
            db,
            to=user.email,
            subject="Reset your Fryday password",
            html_body=html,
            text_body=f"Reset your Fryday password (valid 30 minutes): {link}",
        )
        sent = bool(result.get("sent"))
        reason = result.get("reason")
    except Exception as exc:  # noqa: BLE001 - never leak SMTP errors to the caller
        reason = f"{type(exc).__name__}: {exc}"[:200]

    log_audit(
        db,
        action="PASSWORD_RESET_REQUESTED",
        entity_type="user",
        entity_id=user.id,
        details={"email_sent": sent, "reason": reason},
        request=request,
    )
    db.commit()
    return generic


@router.post("/auth/reset-password")
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Consume a reset token, set the new password and revoke every session."""
    check_rate_limit(request, "reset")
    data = decode_password_reset_token(payload.token)
    try:
        user_id = int(str(data.get("sub")))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This reset link is invalid or has expired.") from exc

    user = db.get(User, user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This reset link is invalid or has expired.")
    if password_reset_fingerprint(user.password_hash) != data.get("pwh"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This reset link has already been used. Request a new one.",
        )

    policy = get_security_policy(db)
    ensure_password_policy(payload.new_password, min_length=policy.password_min_length)
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    for sess in db.query(UserSession).filter(UserSession.user_id == user.id, UserSession.is_revoked.is_(False)).all():
        sess.is_revoked = True
    log_audit(db, action="PASSWORD_RESET_COMPLETED", entity_type="user", entity_id=user.id, user=user, request=request)
    db.commit()
    return {"message": "Password reset successfully. Sign in with your new password."}


@router.get("/join/{token}", response_model=JoinInfo)
def join_info(token: str, db: Session = Depends(get_db)):
    """Public details for a one-time team invite link."""
    user = _pending_invite(db, token)
    return JoinInfo(email=user.email, full_name=user.full_name, role=user.role)  # type: ignore[arg-type]


@router.post("/join/{token}", response_model=TokenResponse)
def join_workspace(
    token: str,
    payload: JoinCompleteRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Accept an invite: set the member's own password and sign them in."""
    check_rate_limit(request, "join", limit=10)
    user = _pending_invite(db, token)
    policy = get_security_policy(db)
    ensure_password_policy(payload.password, min_length=policy.password_min_length)
    user.password_hash = hash_password(payload.password)
    user.must_change_password = False
    user.invite_token_hash = None
    user.invite_expires_at = None
    if payload.full_name:
        user.full_name = payload.full_name.strip()
    log_audit(
        db,
        action="INVITE_ACCEPTED",
        entity_type="user",
        entity_id=user.id,
        user=user,
        request=request,
    )
    return _complete_login(user, request, response, db, policy, method="invite")


@router.get("/users", response_model=list[UserBrief])
def list_users(
    response: Response,
    role: str | None = None,
    limit: int | None = Query(default=None, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(require_roles("super_admin", "project_manager", "hr")),
    db: Session = Depends(get_db),
):
    q = db.query(User).order_by(User.id.asc())
    if current_user.role == "employee":
        q = q.filter(User.id == current_user.id)
    if role:
        q = q.filter(User.role == role)
    response.headers["X-Total-Count"] = str(q.count())
    if limit is not None:
        q = q.offset(offset).limit(limit)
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

    _guard_role_assignment(db, current_user, payload.role)

    policy = get_security_policy(db)
    ensure_password_policy(payload.password, min_length=policy.password_min_length)

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=payload.is_active,
        must_change_password=True,
    )
    db.add(user)
    db.flush()

    if payload.employee_id is not None:
        emp = db.get(Employee, payload.employee_id)
        if not emp:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked employee not found.")
        ensure_employee_access(db, current_user, emp.id)
        if emp.user_id and emp.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This employee profile is already linked to another account.")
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
    record_repeatable_event(db, current_user, "admin_action", "user_management")
    return _to_user_brief(user, db)


@router.post("/users/invite", response_model=InviteUserResponse, status_code=status.HTTP_201_CREATED)
def invite_user(
    payload: InviteUserRequest,
    request: Request,
    current_user: User = Depends(require_roles("super_admin", "project_manager")),
    db: Session = Depends(get_db),
):
    """Create a team account with a one-time temporary password.

    The password is returned exactly once; the member must set their own
    password on first sign-in.
    """
    email = str(payload.email).lower().strip()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A user with this email already exists.")
    _guard_role_assignment(db, current_user, payload.role)

    invite_token = secrets.token_urlsafe(32)
    expires_at = _now_utc() + timedelta(days=7)
    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        # Unusable password until the invite link is completed.
        password_hash=hash_password(secrets.token_urlsafe(32)),
        role=payload.role,
        is_active=True,
        must_change_password=True,
        invite_token_hash=_hash_invite_token(invite_token),
        invite_expires_at=expires_at,
    )
    db.add(user)
    db.flush()

    if payload.employee_id is not None:
        emp = db.get(Employee, payload.employee_id)
        if not emp:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked employee not found.")
        ensure_employee_access(db, current_user, emp.id)
        if emp.user_id and emp.user_id != user.id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This employee profile is already linked to another account.")
        emp.user_id = user.id

    log_audit(
        db,
        action="INVITE_USER",
        entity_type="user",
        entity_id=user.id,
        user=current_user,
        details={"email": user.email, "role": user.role},
        request=request,
    )
    db.commit()
    db.refresh(user)
    record_repeatable_event(db, current_user, "admin_action", "user_management")
    return InviteUserResponse(
        user=_to_user_brief(user, db),
        join_url=f"/?join={invite_token}",
        expires_at=expires_at,
        message="Share this one-time link privately. The member sets their own password when they open it.",
    )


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

    if current_user.role == "project_manager" and user.id != current_user.id and user.role != "employee":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Project Manager can only manage Employee accounts.")
    if user.id == current_user.id and payload.role is not None and payload.role != user.role:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot change your own role.")
    if user.role == "super_admin" and current_user.role != "super_admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only Super Admin can modify Super Admin accounts.")
    if user.id == current_user.id and payload.is_active is False:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot deactivate your own account.")

    changes: dict = {}
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
        changes["full_name"] = user.full_name
    if payload.role is not None and payload.role != user.role:
        _guard_role_assignment(db, current_user, payload.role)
        user.role = payload.role
        changes["role"] = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
        changes["is_active"] = payload.is_active
        if not payload.is_active:
            for sess in db.query(UserSession).filter(UserSession.user_id == user.id, UserSession.is_revoked.is_(False)).all():
                sess.is_revoked = True
    if payload.password:
        policy = get_security_policy(db)
        ensure_password_policy(payload.password, min_length=policy.password_min_length)
        user.password_hash = hash_password(payload.password)
        user.must_change_password = True
        changes["password_reset"] = True
        for sess in db.query(UserSession).filter(UserSession.user_id == user.id, UserSession.is_revoked.is_(False)).all():
            sess.is_revoked = True

    if payload.employee_id is not None:
        prev = db.query(Employee).filter(Employee.user_id == user.id).first()
        if payload.employee_id > 0:
            emp = db.get(Employee, payload.employee_id)
            if not emp:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found.")
            ensure_employee_access(db, current_user, emp.id)
            if emp.user_id and emp.user_id != user.id and current_user.role != "super_admin":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only Super Admin can relink an employee profile that belongs to another account.",
                )
            if prev and prev.id != emp.id:
                prev.user_id = None
            emp.user_id = user.id
            changes["employee_id"] = payload.employee_id
        elif prev:
            prev.user_id = None
            changes["employee_id"] = None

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
    record_repeatable_event(db, current_user, "admin_action", "user_management")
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
    if current_user.role == "project_manager" and user.role != "employee":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Project Manager can only delete Employee accounts.")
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
    record_repeatable_event(db, current_user, "admin_action", "user_management")
    return {"message": "User deleted."}
