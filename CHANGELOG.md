# Changelog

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
