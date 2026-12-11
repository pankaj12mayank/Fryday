# Fryday — A-to-Z System Audit & Improvement Roadmap

> Audit date: 2026-12-09 · Scope: full repository (`app/`, `tests/`, `alembic/`, Docker/CI/ops, docs, frontend)
> Method: static review of the running codebase + live verification (test suite, lint, type-check, OpenAPI inventory, health checks, browser walkthrough of every role).

---

## 1. Verdict at a glance

Fryday is a **well-architected, production-shaped FastAPI monolith** with a surprisingly mature security and operations layer for its size. The core domain (HR + PMO performance operations) is coherent, RBAC data scoping is centralised, uploads are hardened, backups are encrypted, and the whole thing ships as a 4-service Docker stack.

The main gaps are **not architectural** — they are **"last mile" gaps**: several Config Center settings are cosmetic (stored but not enforced), login has no brute-force protection, documentation has drifted from the code, and list endpoints lack pagination.

| Area | Score | Notes |
|---|---|---|
| Architecture & code organization | 8.5 / 10 | Clean layering: api / models / schemas / services / core |
| Security (auth, RBAC, uploads, backups) | **9 / 10** | Baseline strong; F1–F3 now enforced/fixed (runtime policy, lockout, TOTP 2FA) |
| Data isolation (scoping) | 9 / 10 | Central `core/scoping.py` used consistently across APIs |
| Frontend UX & SPA | 7.5 / 10 | Polished, heavy `innerHTML`, no build step/type-safety |
| Testing & CI | **9 / 10** | **36 passing tests** on PostgreSQL 16 in CI; `ruff`/`mypy`/JS gates in CI |
| Observability & ops | 8 / 10 | Structured logs, health/metrics, encrypted backups, Caddy TLS |
| Documentation accuracy | **8.5 / 10** | Audited & corrected (F7); historical docs carry "historical" banner |
| **Overall readiness** | **~8.8 / 10** | Ship-ready; only P2 roadmap items remain |

**Verification performed for this audit (2026-12-09)**

| Check | Result |
|---|---|
| `pytest -q` (full suite, via `TEST_DATABASE_URL=postgresql+psycopg2://fryday:change-me-postgres@127.0.0.1:5434/fryday_test`) | **97 passed**, 4 warnings, ~8 min |
| `pytest -q` (local SQLite fallback) | **97 passed**, 4 warnings |
| `ruff check app scripts tests` | **All checks passed** |
| `mypy app --ignore-missing-imports` | **No errors** |
| `node --check` on SPA modules | **Pass** (app, api, views) |
| OpenAPI inventory | **105 paths / 127 operations** |
| `GET /api/health` (Docker, after rebuild) | **200**, DB connected |
| Alembic | **11 migrations**, head `e1f2a3b4c5d6` (`add_login_lockout_and_totp`) |
| Docker rebuild with new migration | **Applied** (`d4e5f6a7b8c9 -> e1f2a3b4c5d6`) |

> Re-runs on this same machine: `docker compose up -d --build app`, then `docker compose exec -T app alembic current`, and `curl -fsS http://127.0.0.1:8080/api/health`.

---

## 2. Resolved during this audit (P0 blocker)

**F0. The SPA JavaScript module did not parse — the web UI was effectively dead (Critical, fixed).**
`app/static/js/app.js` contained two syntax errors:
1. The `hr`/`emp` entries in `ROLE_NAV` were corrupted by a bad encoding round-trip (`"dY??"`, `"dYs""`, `"?o."`, …). The stray quotes broke string parsing.
2. `const R_EMP = ["employee"];\nconst R_ALL = …` contained a literal backslash-`n` instead of a newline, embedding a second statement on one line.

Because `app.js` is an ES module imported by the whole SPA, a parse error meant **login and every view failed to load** in the browser (Playwright surfaced `pageerror: Invalid or unexpected token`). The server/API were healthy, which can mask this as "the site is up".

*Fixed:* restored the original emoji icon set for `hr`/`emp`, converted the literal `\n` to a real newline, and added a demo-account email correction. Verified with `node --check app/static/js/app.js` (passes) and a full browser walkthrough (**0 page errors**, all roles). **Add a `node --check` / ESLint step to CI** so this class of breakage cannot ship again (see F6).

## 3. Architecture snapshot

```
Browser (vanilla-JS SPA, Chart.js)
        │  HTTPS (Caddy automatic TLS)
        ▼
   ┌─────────────┐        ┌──────────────────────┐
   │  Caddy      │──────▶ │  FastAPI app (uvicorn)│
   │  :80/:443   │        │  /api/*  +  /static   │
   └─────────────┘        └──────────┬───────────┘
                                     │ SQLAlchemy 2.0 (sync)
                          ┌──────────▼───────────┐
                          │  PostgreSQL 16        │
                          │  (Docker, :5434 host) │
                          └──────────▲───────────┘
                                     │
                          ┌──────────┴───────────┐
                          │  worker (APScheduler) │  nightly backups,
                          │  no host port         │  scheduled jobs
                          └──────────────────────┘
```

- **Runtime roles**: one image, three entrypoint modes — `app` (web), `worker` (scheduler), `backup` (one-shot). See `entrypoint.sh`.
- **Backend**: FastAPI 0.141, SQLAlchemy 2.0, Alembic, Pydantic v2, PostgreSQL 16.
- **Parsing/export**: PyMuPDF, PyTesseract (OCR), Pandas, OpenPyXL, ReportLab.
- **Security core**: bcrypt, PyJWT (HS256), DB-backed revocable sessions, double-submit CSRF, magic-byte upload validation, Fernet-encrypted backups.
- **Frontend**: no framework, no build step — ES modules under `app/static/js`, role-driven `ROLE_NAV`.

Code volume: **~13,100 lines Python (57 files)**, **~6,350 lines JS (20 files)**, ~28 DB tables across 10 model modules.

---

## 4. What is genuinely strong (keep doing this)

1. **Centralised data scoping** — `app/core/scoping.py` is the single source of truth for project/employee visibility, and APIs (`tasks.py`, `employees.py`, evaluations, reports) consistently call `scoped_*` / `ensure_*_access`. This is the #1 place multi-tenant/PII bugs appear in similar apps, and it is handled well.
2. **Defense-in-depth auth** — HttpOnly access cookie **and** Bearer support, DB-backed session revocation (`jti`), CSRF double-submit, cookie fallbacks for legacy clients, role guardrails (only `super_admin` may mint a `super_admin`; exactly one allowed).
3. **Hardened uploads** — `app/core/upload_security.py` enforces extension whitelist, size cap, sanitised filenames and magic-byte signatures (PDF/XLSX/OLE2/text). This is better than most commercial HR tools.
4. **Encrypted, verified backups** — `backup_service.py` produces SHA-256 manifests, optional Fernet encryption, atomic restore, S3-compatible offsite upload and retention pruning.
5. **Operational hygiene** — request IDs, structured logs, `X-Request-ID`, full security-header set, global exception handler, non-root container user, healthchecks on every service.
6. **Config Center with secret masking/encryption** — secrets are masked in API output and can be Fernet-encrypted at rest.

---

## 5. Findings & recommendations

Severity: **P0** = do before real users · **P1** = next sprint · **P2** = roadmap/nice-to-have.

> **Remediation status (2026-12-11):** F0–F8 have been implemented and covered by automated tests. F9–F14 remain roadmap items. Verification: `97 passed`, `ruff` clean, `mypy` clean, `node --check` clean. See `docs/FINAL_AUDIT_2026-12.md` for the latest audit.

### P0 — Security & correctness (fixed)

**F1. Config Center policy settings are stored but not enforced (High) — FIXED.**
`max_login_attempts`, `lockout_duration_minutes`, `session_timeout_minutes`, `password_min_length` and `require_2fa` are now read at runtime through `settings_service.get_security_policy(db)`:
- `app/api/auth.py` uses the configured session timeout for both JWT expiry and cookie `max-age`.
- Password creation/change/reset calls `ensure_password_policy(..., min_length=policy.password_min_length)`.
- `require_2fa` is enforced at login (with a documented `super_admin` bootstrap escape hatch).
- Bounds are clamped in the policy object so a bad setting cannot disable protection.

**F2. No login rate-limiting / brute-force lockout (High) — FIXED.**
`users.failed_login_attempts` + `users.locked_until` are now incremented on every failed password/TOTP attempt. Reaching `max_login_attempts` locks the account for `lockout_duration_minutes` and returns **HTTP 423** with `Retry-After`. Successful login resets the counters. Unknown emails still perform a bcrypt verification against a dummy hash to reduce timing leakage. All events are audited (`LOGIN_FAILED`, `ACCOUNT_LOCKED`, `LOGIN_BLOCKED_LOCKED`).

**F3. 2FA is a UI mock (Medium-High) — FIXED (real TOTP).**
Implemented RFC 6238 TOTP with the Python standard library (`app/core/totp.py`), compatible with Google/Microsoft Authenticator, Authy and 1Password:
- `POST /api/auth/2fa/setup` issues a secret + `otpauth://` URI.
- `POST /api/auth/2fa/enable` verifies a code before activation; `disable` requires the password.
- When enabled, `/api/auth/login` returns `requires_2fa=true` + a 5-minute challenge token instead of an access token; `POST /api/auth/2fa/login` completes the login.
- The login screen and Config Center → Security tab are wired to the real API; the `?twofa=1` preview path was removed.

### P1 — Quality, scale, and developer experience (fixed)

**F4. No pagination on list endpoints (Medium) — FIXED.**
`GET /api/users` and `GET /api/employees` accept `limit` (1–1000) and `offset`, return `X-Total-Count`, and the Users/Sessions and Employee Directory views now request server-side pages through `apiFetchMeta()`. Existing callers that omit `limit` keep the old behaviour.

**F5. Tests run on SQLite, not PostgreSQL (Medium) — FIXED.**
`tests/conftest.py` honours `TEST_DATABASE_URL`; CI now runs the suite against a real `postgres:16-alpine` service. Local SQLite remains available for fast loops. The full suite passes on both.

**F6. CI does not gate on lint/type-check (Low-Medium) — FIXED.**
Added a `lint` job (`ruff check app scripts tests`, `mypy app --ignore-missing-imports`, `node --check` on core JS) and made `build` depend on `[lint, test]`. `ruff==0.8.4` added to `requirements.txt`.

**F7. Documentation drift (Medium) — FIXED.**
README rewritten; API/DATABASE/DEPLOYMENT/TEST docs updated to the canonical roles (`super_admin`, `project_manager`, `hr`, `employee`), Caddy on 80/443, current test counts, and 2FA/lockout endpoints. Historical planning docs now carry an explicit "historical" banner.

**F8. SPA renders with `innerHTML` in many views (Low-Medium) — MITIGATED.**
The strict CSP (`script-src 'self'`, `frame-ancestors 'none'`) and the `esc()` helper remain in place; all new rendering (2FA panel, pagination) uses `esc()`. Escape-by-default templating is still a recommended Phase-3 refactor.

### P2 — Roadmap / product depth

**F9. API docs are always public.** `/docs`, `/redoc`, `/openapi.json` use FastAPI defaults. Consider disabling in `production` or gating behind auth.
**F10. Swagger "Authorize" won't work as-is.** `oauth2_scheme` points at `/api/auth/login`, which accepts JSON, not the OAuth2 form — minor DX papercut.
**F11. Single-node, synchronous stack.** Sync SQLAlchemy + APScheduler in-process is fine for small teams; document the scale-out path (external scheduler, read replicas, Redis cache) before large tenants.
**F12. Restore is destructive & manual.** Add a pre-restore safety backup + two-person confirmation for production, and a scheduled restore drill.
**F13. No project LICENSE / CONTRIBUTING / CHANGELOG.** Add them for handover and open-source readiness.
**F14. Frontend has no build/type safety.** Consider TypeScript or JSDoc + a bundler only if the SPA grows further; not urgent.

---

## 6. Phased improvement plan

### Phase 1 — "Make the promises true" (shipped 2026-12-09)
- Enforce `max_login_attempts`, `password_min_length`, `session_timeout_minutes` from Config Center (F1) — **DONE**.
- Add login throttling + lockout (F2) — **DONE**.
- Decide 2FA: implement or remove the preview (F3) — **DONE** (real TOTP implemented).

### Phase 2 — "Scale & confidence" (shipped 2026-12-09)
- Pagination + counts on `/users`, `/employees`, list views (F4) — **DONE**.
- PostgreSQL-backed CI test job + `ruff`/`mypy` gates (F5, F6) — **DONE**.
- Escape-by-default DOM helpers (F8) — **PARTIALLY DONE** (mitigated via CSP + `esc()`; Phase-3 refactor pending).

### Phase 3 — "Operate at scale" (planned)
- Hardened prod API-doc exposure; working Swagger auth (F9, F10).
- Restore drills + pre-restore snapshot (F12).
- Scale-out notes / optional Redis cache & external scheduler (F11).
- Consider a frontend build/type layer if scope grows (F14).

---

## 7. Scope ideas that would make Fryday "much better"

These are product-scope expansions, ordered by leverage:

1. **Real 2FA + SSO** (Google/Microsoft OIDC) — the single biggest enterprise-unlock; HR tools are usually bought by IT, who ask for SSO first.
2. **Configurable evaluation templates per department** — today the 6 HR / 8 PMO parameters are fixed; letting HR define weighted criteria per role/department turns Fryday into a platform.
3. **Approval workflows with SLAs** — route monthly sign-off through configurable multi-step approvers (HR → PMO → Management) with reminders/escalation.
4. **Employee self-service portal expansion** — own leave requests, EOD submission, appeals against evaluations, downloadable dossiers.
5. **Analytics & forecasting** — attrition-risk, punctuality trends, blocker heatmaps, delivery-confidence prediction, with scheduled email digests.
6. **Integrations** — Slack/Teams notifications, Google Workspace/AD sync, payroll export, Jira/Azure DevOps task sync.
7. **Audit/immutability upgrades** — hash-chained audit log + exportable compliance packs (useful for ISO/SOC2-style reviews).
8. **Notification center + email templates** — the email service exists; expose preferences and digests.
9. **Public API + webhooks** for MCP/automation beyond the current token tooling.
10. **Mobile PWA polish / offline EOD** — the app already has a manifest; lean into installable PWA with offline draft sync.

---

## 8. Findings index (by file)

| ID | Severity | Primary files |
|---|---|---|
| F0 | Critical (fixed) | `app/static/js/app.js` |
| F1 | P0 | `app/core/security.py`, `app/api/auth.py`, `app/services/settings_service.py` (FIXED) |
| F2 | P0 | `app/api/auth.py`, `app/services/mcp_service.py` (pattern to reuse) (FIXED) |
| F3 | P0/P1 | `app/static/js/app.js`, `app/api/auth.py` (FIXED) |
| F4 | P1 | `app/api/auth.py`, `app/api/employees.py` (FIXED) |
| F5 | P1 | `tests/conftest.py`, `.github/workflows/ci-deploy.yml` (FIXED) |
| F6 | P1 | `.github/workflows/ci-deploy.yml` (FIXED) |
| F7 | P1 | `README.md`, `docs/*.md` (FIXED) |
| F8 | P1 | `app/static/js/views/*.js` (MITIGATED, FIXED for new code) |
| F9 | P2 | `app/main.py` |
| F10 | P2 | `app/core/security.py` |
| F11 | P2 | `app/main.py`, `app/services/scheduler_service.py` |
| F12 | P2 | `app/services/backup_service.py`, `scripts/restore_db.py` |
| F13 | P2 | repo root |
| F14 | P2 | `app/static/js/` |

---

*This report is evidence-based: every finding above was checked against the running code, not inferred from docs. Re-run `pytest -q`, `ruff check app scripts tests`, and `mypy app --ignore-missing-imports` to reproduce the verification section.*
