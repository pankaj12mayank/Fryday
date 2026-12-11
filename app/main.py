"""FastAPI application entrypoint with structured logging, global error handling, security headers, and CSRF protection."""

from contextlib import asynccontextmanager
import logging
from pathlib import Path
import time
from uuid import uuid4

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Request, status
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from app.api.router import api_router
from app.core.audit import log_audit
from app.core.config import get_settings
from app.core.database import SessionLocal, get_db
from app.core.logging_config import configure_logging
from app.core.security import ACCESS_COOKIE_NAME, CSRF_COOKIE_NAME, constant_time_equals
from app.services.challenge_service import ensure_challenge_defaults
from app.services.scheduler_service import ensure_default_jobs, sync_scheduler_jobs
from app.services.settings_service import ensure_defaults

STATIC_DIR = Path(__file__).resolve().parent / "static"
configure_logging()
logger = logging.getLogger("teampulse.http")
_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_CSRF_EXEMPT_PATHS = {"/api/auth/login", "/api/auth/2fa/login", "/api/health"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Bootstrap default system settings, scheduled jobs and start the APScheduler background runner."""
    settings = get_settings()
    if settings.ENVIRONMENT == "production" and "change" in settings.SECRET_KEY.lower():
        logger.warning("SECURITY WARNING: Default SECRET_KEY detected in production; configure SECRET_KEY via environment variable.")
    db_dep = app.dependency_overrides.get(get_db, get_db)
    gen = db_dep()
    db = next(gen)
    scheduler: BackgroundScheduler | None = None
    if settings.SCHEDULER_ENABLED:
        scheduler = BackgroundScheduler()
        scheduler.start()
    try:
        ensure_defaults(db)
        ensure_challenge_defaults(db)
        ensure_default_jobs(db)
        if scheduler is not None:
            sync_scheduler_jobs(scheduler, db)
        yield
    finally:
        try:
            if scheduler is not None:
                scheduler.shutdown(wait=False)
        finally:
            try:
                next(gen)
            except StopIteration:
                pass
            db.close()


class NoCacheStaticFiles(StaticFiles):
    """Static file server that never lets browsers cache (avoids stale SPA bundles)."""

    async def get_response(self, path: str, scope: Scope) -> Response:  # type: ignore[override]
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return response


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version="1.0.0",
        lifespan=lifespan,
    )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        req_id = getattr(request.state, "request_id", uuid4().hex[:12])
        logger.exception("Unhandled error request_id=%s method=%s path=%s", req_id, request.method, request.url.path)
        # Persist fatal errors into the unified activity log (best effort; never mask the 500 response).
        try:
            with SessionLocal() as audit_db:
                log_audit(
                    audit_db,
                    action="SYSTEM_ERROR",
                    entity_type="http_request",
                    entity_id=req_id,
                    user=None,
                    details={
                        "request_id": req_id,
                        "method": request.method,
                        "path": request.url.path,
                        "error_type": type(exc).__name__,
                        "message": str(exc)[:2000],
                    },
                    request=request,
                )
                audit_db.commit()
        except Exception:  # pragma: no cover - diagnostic path must never crash the response
            logger.exception("Failed to persist SYSTEM_ERROR audit entry request_id=%s", req_id)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "An unexpected server error occurred.", "request_id": req_id},
        )

    @app.middleware("http")
    async def security_logging_and_csrf_middleware(request: Request, call_next):
        req_id = uuid4().hex[:12]
        request.state.request_id = req_id
        started = time.perf_counter()
        path = request.url.path
        method = request.method.upper()

        # Origin check when ALLOWED_ORIGINS env var is configured
        if settings.ALLOWED_ORIGINS.strip() and method in _UNSAFE_METHODS and path.startswith("/api/"):
            origin = request.headers.get("origin")
            if origin:
                allowed = {o.strip().rstrip("/") for o in settings.ALLOWED_ORIGINS.split(",") if o.strip()}
                if origin.rstrip("/") not in allowed:
                    return JSONResponse(
                        status_code=status.HTTP_403_FORBIDDEN,
                        content={"detail": "Origin rejected by CORS/CSRF policy."},
                    )

        # Double-submit CSRF enforcement for cookie-based mutations (and explicit CSRF-header checks)
        if method in _UNSAFE_METHODS and path.startswith("/api/") and path not in _CSRF_EXEMPT_PATHS:
            has_bearer = (request.headers.get("authorization") or "").lower().startswith("bearer ")
            cookie_access = request.cookies.get(ACCESS_COOKIE_NAME) or request.cookies.get("teampulse_access")
            cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME) or request.cookies.get("teampulse_csrf")
            header_csrf = request.headers.get("x-csrf-token")
            if (cookie_access and not has_bearer) or (header_csrf is not None and cookie_csrf is not None):
                if not constant_time_equals(cookie_csrf, header_csrf):
                    return JSONResponse(
                        status_code=status.HTTP_403_FORBIDDEN,
                        content={"detail": "CSRF validation failed: missing or invalid X-CSRF-Token."},
                    )

        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - started) * 1000, 1)

        if path.startswith("/api/"):
            logger.info(
                "req_id=%s method=%s path=%s status=%s duration_ms=%s ip=%s",
                req_id,
                method,
                path,
                response.status_code,
                elapsed_ms,
                request.client.host if request.client else "-",
            )

        # Security headers & Request ID
        response.headers["X-Request-ID"] = req_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; frame-ancestors 'none';",
        )
        is_https = (
            settings.HTTPS_ENABLED
            or request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").lower() == "https"
        )
        if is_https:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

        return response

    app.include_router(api_router)
    app.mount("/static", NoCacheStaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def serve_spa():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/sw.js", include_in_schema=False)
    def service_worker():
        return FileResponse(
            STATIC_DIR / "sw.js",
            media_type="application/javascript",
            headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
        )

    @app.get("/api/app/downloads", include_in_schema=False)
    def app_downloads():
        """Public availability map for the installable app packages."""
        downloads = STATIC_DIR / "downloads"
        packages = {
            "windows": ("Fryday-Setup-Windows.exe", "Windows 10/11 installer"),
            "macos": ("Fryday-macOS.dmg", "macOS universal disk image"),
        }
        platforms = {}
        for key, (filename, label) in packages.items():
            path = downloads / filename
            platforms[key] = {
                "label": label,
                "available": path.is_file(),
                "url": f"/static/downloads/{filename}",
                "size_bytes": path.stat().st_size if path.is_file() else None,
            }
        return {
            "pwa": {
                "available": True,
                "manifest": "/static/manifest.json",
                "note": "Install from the browser for the full offline-capable app on Windows, macOS and Android.",
            },
            "platforms": platforms,
        }

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon():
        ico_path = STATIC_DIR / "favicon.ico"
        if ico_path.is_file():
            return FileResponse(ico_path, media_type="image/x-icon")
        return FileResponse(STATIC_DIR / "favicon.svg", media_type="image/svg+xml")

    return app


app = create_app()
