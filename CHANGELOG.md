# Changelog

## 1.7.0 - 2026-12-12

### Employee self-service polish

- Reports & Exports: cleaner filter/action layout, the report type is a label when there is only one, and self-service accounts no longer see employee or department pickers.
- Individual monthly report preview restructured into readable Measured Data / Reviewer Observations rows.
- Employee Profile: no employee switcher for self-service accounts.
- App download dialog shows the desktop package version next to its size.

## 1.6.0 - 2026-12-12

Hardening release from the full QA audit (`docs/QA_AUDIT_2026-12-12.md`).

### Security

- Access tokens now require `type=access` and a tracked session (fixes a verified 2FA bypass).
- Default/weak `SECRET_KEY` is refused in production and warned everywhere; encryption keys no longer silently derive in production.
- PM privilege escalation closed: no self role change, no HR account management, MCP tokens only for self, sessions/settings/schedules restricted.
- Canonical `APP_BASE_URL` for reset links, proxy headers trusted only when configured, forwarded-IP allowlist.
- Auth rate limiting on login/2FA/setup/join/reset; first-run setup restricted to the host machine.
- Service-worker API cache purged on logout.

### Data integrity

- Approved daily records are never silently rescored; monthly regeneration reopens rejected gates and never mutates management-approved records.
- Backups include the Alembic revision, restore verifies it, only touches tables present in the archive and takes a safety backup first.
- Backup snapshots use a single repeatable-read transaction; manual backups are encrypted by default and hashed after encryption.
- Duplicate EOD/delivery records prevented; upload overwrites respect sign-off locks and reset EOD review state.
- Fixed the `monthly_generation` job (`run_day_of_month` parsing + missing handler), org-timezone cron and handler dates.

### Offline, PWA and desktop

- The service worker now precaches the complete module graph (guarded by a test), with separate shell/runtime caches.
- Offline queue: honest failure when full, owner-aware dedupe, retry classification, no lost items during flush.
- Queueing on server-unreachable (not just `navigator.onLine`).
- Desktop: redirects can no longer re-point the saved workspace, IPC validates the sender, LAN URL keeps the workspace scheme/port, window bounds are clamped.

### UI

- Employee Reports no longer 403s; Smart Assist reads the real cockpit exception keys.
- MCP token stays visible until copied; config masking survives save.
- Command palette respects roles and cancels stale searches; modal focus is trapped/restored.
- Toasts and the offline bar sit above the mobile quick bar; onboarding is only dismissed on finish/skip.

## 1.5.0 - 2026-12-12

### Team experience

- Global search (Ctrl+K) across people, projects, tasks and accounts, role-scoped.
- One-time invite links: admins share a link, members set their own password and join.
- First-login onboarding tour for every role.
- Mobile quick bar (Today, Tasks/EOD, Search, Alerts) and desktop-native notifications.
- Notifications for new task assignments and kudos; the daily digest job stays server-side.

### Docs and release

- Detailed future scope in `docs/FUTURE_SCOPE.md`; simple free-to-paid deployment plan in `docs/DEPLOYMENT_PLAN_FREE_TO_PAID.md`.
- Windows app 1.5.0 with LAN address + QR sharing, update prompt and offline-first launch.

## 1.4.0 - 2026-12-12

### Workspace onboarding

- First-run admin registration wizard: an empty workspace creates its Super Admin from the login page; a default admin is no longer created silently.
- Team invitations with a one-time temporary password; invited accounts must set their own password on first sign-in.
- Forced password change after an admin password reset; pending accounts are flagged in Users & Sessions.

### Desktop app (Windows)

- Workspace auto-discovery and offline-first launch from the service-worker cache.
- Setup screen with automatic retry, LAN workspace address and QR code for team members.
- Connection state in the window title, Sync now / Copy workspace address menu actions, and update prompts when the server publishes a newer installer.

### Offline

- Kudos joins the offline mutation queue; cached sessions survive an unreachable server instead of being signed out.

## 1.1.0 - 2026-12-11

### Product

- Redesigned Today cockpit for every role: 3D hero, KPI cards, exception and score charts.
- Challenges: role-specific missions, visible daily/weekly progress, level and reset explanation, XP wired to admin actions.
- Password reset from the login page (email link, single-use, all sessions revoked).
- Sidebar identity shown once, streak/level chip on every page.
- HR no longer sees Admin; Config, Users, Activity, MCP and Smart Assist are Super Admin / PMO only.

### Data and workflow

- Upload batches report `processed`, `partial` or `skipped` honestly; resolving unmatched rows flips a batch to processed.
- Manual matching searches the whole scoped directory by name, code, email or department, with same-name disambiguation.
- Upload batches and database backups can be deleted with confirmation until sign-off.
- Unified Activity & Logs (audit, security, sessions, fatal errors) with per-page clear.
- Approval flow: no duplicate decisions, rejection remarks required, enforced HR → PMO → management sequence.

### Platform

- Installable PWA with offline queue, owner scoping and reconnect sync.
- Electron desktop shell for Windows: version 1.1.0, Fryday icon, code-signing support.
- Windows installer published through `/api/app/downloads` when present; macOS/iOS/Android use the PWA.
- MCP token create/revoke/delete with a setup guide; built-in tools stay available by default.
- SEO/GEO: metadata, Open Graph/Twitter image, JSON-LD, robots.txt, sitemap.xml, llms.txt.
- SMTP settings live only under Notifications; Data Sources covers Drive and the email inbox.

## 1.0.0 - 2026-11-27

- Initial Fryday release: HR/PMO ingestion, evaluations, three-gate monthly sign-off, reports, dashboards, challenges, AI providers, MCP, backups and RBAC.
