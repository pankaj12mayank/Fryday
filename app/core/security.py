"""Security helpers: JWT tokens, password hashing, and FastAPI auth dependencies.

Password hashing is bcrypt-only (direct ``bcrypt`` library) to avoid passlib's
``bcrypt>=4`` incompatibility bug and to keep hashes verifiable across runtime
environments. Legacy ``$2b$`` hashes remain valid; new hashes use ``$2b$`` via
``bcrypt.hashpw``.
"""

from datetime import UTC, datetime, timedelta
import hashlib
import secrets

import bcrypt
import jwt
from fastapi import Cookie, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.models.user import User, UserSession
from app.schemas.auth import TokenResponse as Token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)
VALID_ROLES = ("super_admin", "project_manager", "hr", "employee")
ACCESS_COOKIE_NAME = "Fryday_access"
REFRESH_COOKIE_NAME = "Fryday_refresh"
CSRF_COOKIE_NAME = "Fryday_csrf"
# Backward-compatible cookie names accepted on read (older tests/clients)
LEGACY_ACCESS_COOKIE_NAMES = ("teampulse_access",)
LEGACY_CSRF_COOKIE_NAMES = ("teampulse_csrf",)
MIN_PASSWORD_LENGTH = 8
_LOGIN_PATH = "/api/auth/login"


def hash_password(password: str) -> str:
    """Hash a plaintext password with bcrypt ($2b$)."""
    salt = bcrypt.gensalt(rounds=12)
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a bcrypt hash; never raises on bad input."""
    if not isinstance(plain_password, str) or not isinstance(hashed_password, str) or not hashed_password:
        return False
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:  # noqa: BLE001
        return False


def password_policy_violations(password: str, min_length: int = MIN_PASSWORD_LENGTH) -> list[str]:
    """Return a list of password policy violations (empty when password is acceptable)."""
    issues: list[str] = []
    if not isinstance(password, str):
        return ["Password must be a string."]
    required = max(int(min_length or MIN_PASSWORD_LENGTH), MIN_PASSWORD_LENGTH)
    if len(password) < required:
        issues.append(f"Password must be at least {required} characters.")
    if not any(c.isupper() for c in password):
        issues.append("Password must include at least one uppercase letter.")
    if not any(c.islower() for c in password):
        issues.append("Password must include at least one lowercase letter.")
    if not any(c.isdigit() for c in password):
        issues.append("Password must include at least one number.")
    # bcrypt only uses the first 72 bytes; reject longer inputs instead of
    # silently ignoring the rest of a passphrase.
    if len(password.encode("utf-8")) > 72:
        issues.append("Password must be at most 72 bytes.")
    return issues


def ensure_password_policy(password: str, min_length: int = MIN_PASSWORD_LENGTH) -> None:
    """Raise HTTP 400 if the password does not satisfy the runtime policy."""
    issues = password_policy_violations(password, min_length=min_length)
    if issues:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=" ".join(issues))


def issue_csrf_token() -> str:
    """Generate a random CSRF double-submit token."""
    return secrets.token_urlsafe(32)


# Backward-compatible alias used by older auth code paths.
generate_csrf_token = issue_csrf_token


def constant_time_equals(left: str | None, right: str | None) -> bool:
    """Constant-time string compare that tolerates None values."""
    if not isinstance(left, str) or not isinstance(right, str):
        return False
    return secrets.compare_digest(left, right)


def utcnow() -> datetime:
    """Current UTC timestamp with timezone info."""
    return datetime.now(UTC)


def request_is_https(request: Request | None = None) -> bool:
    """Whether this request is HTTPS, trusting forwarded headers only when configured."""
    settings = get_settings()
    if settings.SECURE_COOKIES or settings.HTTPS_ENABLED:
        return True
    if request is None:
        return False
    if request.url.scheme == "https":
        return True
    if settings.TRUST_PROXY_HEADERS and request.headers.get("x-forwarded-proto", "").lower() == "https":
        return True
    return False


def _secure_cookie_enabled(request: Request | None = None) -> bool:
    return request_is_https(request)


def set_auth_cookies(response: Response, token: Token, request: Request | None = None) -> None:
    """Set access, refresh and CSRF cookies on the response."""
    settings = get_settings()
    secure = _secure_cookie_enabled(request)
    max_age = int(settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60)
    refresh_max_age = max_age * 7
    csrf = token.csrf_token or issue_csrf_token()

    response.set_cookie(ACCESS_COOKIE_NAME, token.access_token, max_age=max_age, httponly=True, secure=secure, samesite="lax", path="/")
    refresh_val = getattr(token, "refresh_token", None) or token.access_token
    response.set_cookie(REFRESH_COOKIE_NAME, refresh_val, max_age=refresh_max_age, httponly=True, secure=secure, samesite="lax", path="/")

    # CSRF token is intentionally readable by JS (httponly=False) for double-submit header.
    response.set_cookie(
        CSRF_COOKIE_NAME,
        csrf,
        max_age=max_age,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
    )


def clear_auth_cookies(response: Response, request: Request | None = None) -> None:
    """Clear auth cookies on logout / invalid session."""
    secure = _secure_cookie_enabled(request)
    response.delete_cookie(ACCESS_COOKIE_NAME, path="/", secure=secure, samesite="lax")
    response.delete_cookie(REFRESH_COOKIE_NAME, path="/", secure=secure, samesite="lax")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/", secure=secure, samesite="lax")


def _normalize_role(role: str | None) -> str:
    return (role or "").strip().lower()


def create_access_token(data: dict | None = None, expires_delta: timedelta | None = None, **kwargs) -> str:
    """Create a signed JWT access token with jti and exp claims.

    Accepts either a data dict (new style) or keyword claims (legacy style: user_id/email/role/jti).
    """
    settings = get_settings()
    if data is None:
        data = {}
    to_encode = dict(data)
    to_encode.update(kwargs)
    # Normalize legacy claim names
    if "user_id" in to_encode and "sub" not in to_encode:
        # keep user_id, also set sub for compatibility
        email = to_encode.get("email")
        if email:
            to_encode["sub"] = str(email).lower()
    if "jti" not in to_encode:
        to_encode["jti"] = secrets.token_hex(16)
    expire = utcnow() + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire, "iat": utcnow(), "type": "access"})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm="HS256")


PASSWORD_RESET_PURPOSE = "password_reset"


def _password_fingerprint(password_hash: str) -> str:
    """Short fingerprint so a reset link dies as soon as the password changes."""
    return hashlib.sha256((password_hash or "").encode("utf-8")).hexdigest()[:16]


def create_password_reset_token(user: User) -> str:
    """Signed, 30-minute, single-use password reset token (no session is created)."""
    settings = get_settings()
    now = utcnow()
    payload = {
        "sub": str(user.id),
        "purpose": PASSWORD_RESET_PURPOSE,
        "pwh": _password_fingerprint(user.password_hash),
        "iat": now,
        "exp": now + timedelta(minutes=30),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")


def decode_password_reset_token(token: str) -> dict:
    """Validate a reset token; raises 400 for anything that is not a live reset token."""
    try:
        payload = jwt.decode(token, get_settings().SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This reset link is invalid or has expired.") from exc
    if payload.get("purpose") != PASSWORD_RESET_PURPOSE:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This reset link is invalid or has expired.")
    return payload


def password_reset_fingerprint(password_hash: str) -> str:
    return _password_fingerprint(password_hash)


def create_refresh_token(data: dict, expires_delta: timedelta | None = None) -> str:
    """Create a signed JWT refresh token."""
    settings = get_settings()
    to_encode = dict(data)
    if "jti" not in to_encode:
        to_encode["jti"] = secrets.token_hex(16)
    expire = utcnow() + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 7))
    to_encode.update({"exp": expire, "iat": utcnow(), "type": "refresh"})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm="HS256")


TWO_FACTOR_CHALLENGE_MINUTES = 5


def create_2fa_challenge_token(user: User) -> str:
    """Create a short-lived token that only permits completing a 2FA login."""
    settings = get_settings()
    now = utcnow()
    payload = {
        "sub": user.email,
        "user_id": user.id,
        "type": "2fa",
        "purpose": "login",
        "jti": secrets.token_hex(16),
        "iat": now,
        "exp": now + timedelta(minutes=TWO_FACTOR_CHALLENGE_MINUTES),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")


def decode_2fa_challenge_token(token: str) -> dict:
    """Decode and validate a 2FA challenge token (raises on invalid/expired)."""
    settings = get_settings()
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
    if payload.get("type") != "2fa" or payload.get("purpose") != "login":
        raise ValueError("Not a 2FA login challenge token.")
    return payload


def _session_from_token(db: Session, payload: dict) -> UserSession | None:
    jti = payload.get("jti")
    if not jti:
        return None
    return db.query(UserSession).filter(UserSession.jti == str(jti)).first()


def record_user_session(db: Session, user: User, token: str, request: Request | None = None) -> UserSession:
    """Persist a newly issued JWT session for revocation and audit."""
    settings = get_settings()
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
    jti = str(payload.get("jti") or secrets.token_hex(16))
    exp_raw = payload.get("exp")
    if isinstance(exp_raw, (int, float)):
        expires_at = datetime.fromtimestamp(exp_raw, tz=UTC)
    else:
        expires_at = utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    existing = db.query(UserSession).filter(UserSession.jti == jti).first()
    if existing:
        return existing

    ip_address = request.client.host if request and request.client else None
    user_agent = (request.headers.get("user-agent") if request else None) or ""
    sess = UserSession(
        user_id=user.id,
        jti=jti,
        ip_address=ip_address[:64] if ip_address else None,
        user_agent=user_agent[:512] if user_agent else None,
        created_at=utcnow(),
        last_seen_at=utcnow(),
        expires_at=expires_at,
        is_revoked=False,
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return sess


def revoke_session(db: Session, jti: str, user: User | None = None) -> bool:
    """Revoke a session by JTI. If user is provided, only allow self/HR/admin rules at endpoint level."""
    sess = db.query(UserSession).filter(UserSession.jti == jti).first()
    if not sess:
        return False
    sess.is_revoked = True
    setattr(sess, 'revoked_at', utcnow())
    db.commit()
    return True


def _decode_token(token: str) -> dict:
    """Decode an access token only.

    Password-reset and 2FA challenge tokens are signed with the same key, so the
    token type must be checked here or they would authenticate as the user.
    """
    settings = get_settings()
    payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Not an access token.")
    return payload


def _resolve_user_from_payload(db: Session, payload: dict) -> tuple[User, UserSession | None]:
    email = payload.get("sub")
    if not email:
        # Legacy tokens may carry user_id/email in different shapes
        uid = payload.get("user_id")
        if uid is not None:
            user = db.get(User, int(uid))
            if not user or not user.is_active:
                raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive or missing user.")
            sess = _session_from_token(db, payload)
            return user, sess
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload.")
    user = db.query(User).filter(User.email == str(email).lower()).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Inactive or missing user.")

    # Enforce server-side session tracking/revocation. Fail closed: a token
    # without a matching tracked session (e.g. a 2FA challenge or reset token)
    # must never authenticate.
    sess = _session_from_token(db, payload)
    if sess is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is no longer valid. Sign in again.",
        )
    now = utcnow()
    if sess.is_revoked:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session has been revoked.")
    if sess.expires_at and sess.expires_at.replace(tzinfo=UTC) < now:
        sess.is_revoked = True
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired.")
    # Throttle the write: updating this row on every request amplifies load.
    if not sess.last_seen_at or (now - sess.last_seen_at.replace(tzinfo=UTC)).total_seconds() > 120:
        sess.last_seen_at = now
        db.commit()

    return user, sess


def _resolve_user_from_request(request: Request, db: Session, raw_token: str | None) -> User | None:
    if not raw_token:
        for name in LEGACY_ACCESS_COOKIE_NAMES:
            raw_token = request.cookies.get(name)
            if raw_token:
                break
    if not raw_token:
        return None
    try:
        payload = _decode_token(raw_token)
    except Exception:
        return None
    try:
        user, sess = _resolve_user_from_payload(db, payload)
    except Exception:
        return None
    request.state.session_jti = payload.get("jti")
    request.state.session_csrf = getattr(sess, "csrf_token", None) if sess else None
    if not request.state.session_csrf:
        for name in LEGACY_CSRF_COOKIE_NAMES:
            if request.cookies.get(name):
                request.state.session_csrf = request.cookies.get(name)
                break
    return user


def get_current_user_optional(
    request: Request,
    db: Session,
) -> User | None:
    auth = request.headers.get("authorization") or ""
    token = None
    if auth.lower().startswith("bearer "):
        token = auth.split(" ", 1)[1].strip()
    token = token or request.cookies.get(ACCESS_COOKIE_NAME)
    return _resolve_user_from_request(request, db, token)


def get_current_user(
    request: Request,
    response: Response,
    token: str | None = Depends(oauth2_scheme),
    access_cookie: str | None = Cookie(default=None, alias=ACCESS_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the authenticated user from Bearer token or HTTP-only access cookie."""
    raw_token = token or access_cookie
    user = _resolve_user_from_request(request, db, raw_token)
    if user:
        return user
    # Preserve old error semantics where possible
    if not raw_token:
        for name in LEGACY_ACCESS_COOKIE_NAMES:
            raw_token = request.cookies.get(name)
            if raw_token:
                break
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated.")
    try:
        _decode_token(raw_token)
    except jwt.ExpiredSignatureError as exc:
        clear_auth_cookies(response, request)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired.") from exc
    except jwt.PyJWTError as exc:
        clear_auth_cookies(response, request)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token.") from exc
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or inactive session.")


def require_roles(*roles: str):
    """Dependency factory enforcing RBAC role membership."""
    allowed = {_normalize_role(r) for r in roles}

    def dependency(current_user: User = Depends(get_current_user)) -> User:
        role = _normalize_role(current_user.role)
        if role not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions.")
        return current_user

    return dependency


def is_admin(user: User | None) -> bool:
    return bool(user and _normalize_role(user.role) == "super_admin")


def is_pm(user: User | None) -> bool:
    return bool(user and _normalize_role(user.role) == "project_manager")


def is_hr(user: User | None) -> bool:
    return bool(user and _normalize_role(user.role) == "hr")