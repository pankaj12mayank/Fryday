# Fryday Future Scope

Detailed backlog for what comes after 1.5.0. Priorities are a suggestion, not a promise.

Legend: **P1** next, **P2** soon, **P3** later.

## 1. Distribution and updates

- **P1 - Code signing.** SignPath Foundation (free for this MIT repo) is wired in CI. Apply for approval, then set the SignPath variables/secrets. Alternative: Certum OSS certificate or Azure Trusted Signing.
- **P1 - Silent auto-update.** Today the exe detects a newer installer and asks. Next: `electron-updater` with a feed served by the workspace, background download, install on restart.
- **P2 - Release channels.** Stable/beta tags, rollback to the previous installer, version badge in the app.
- **P2 - Download page polish.** Show version, release date and changelog next to the Windows package.

## 2. Notifications and communication

- **P1 - Web push.** Service-worker push for installed PWA/desktop when the app is closed (requires VAPID keys and a subscription table).
- **P1 - Per-user daily digest.** Today's email digest is a staff overview. Next: each user gets their own pending items (reviews, sign-offs, tasks, missing EOD).
- **P2 - Notification preferences.** Per category (tasks, approvals, kudos, challenges), quiet hours, email on/off.
- **P2 - Slack / Teams / WhatsApp webhooks.** One outbound message per important event.
- **P3 - Mentions and comments.** `@user` in task/review notes with a notification.

## 3. Mobile and offline

- **P1 - PWA push + install prompts** on Android.
- **P1 - More queued writes.** Leave requests, task comments, bulk EOD, evaluation drafts. Conflict UI when a queued item is rejected.
- **P2 - Background sync** so the queue flushes even if the app was closed.
- **P2 - Camera capture** for attendance/scrum documents.
- **P3 - Biometric app lock** (WebAuthn) on mobile/desktop.

## 4. Daily work experience

- **P1 - Onboarding improvements.** Role-specific tour, sample workspace, "next best action" card on Today.
- **P1 - Saved filters and views.** Per user, per list (tasks, uploads, evaluations).
- **P2 - Bulk actions.** Multi-select approve/reject/assign in tables.
- **P2 - Task board.** Drag-and-drop Kanban by sprint with WIP limits.
- **P2 - Calendar view.** Leave, reviews, sign-off deadlines, holidays in one calendar.
- **P3 - In-app help center** with searchable guides and keyboard shortcuts.

## 5. HR and PMO workflow

- **P1 - Scheduled reports.** Email PDF/Excel dossiers weekly/monthly to managers.
- **P1 - Share links.** Read-only, expiring report links for stakeholders.
- **P2 - AI evaluation drafts** (Smart Assist): draft scores with evidence citations; human approval stays mandatory.
- **P2 - Bulk evaluation import** from Excel with validation.
- **P3 - Talent review.** 9-box grid, promotion/raise recommendations backed by evidence.

## 6. Admin, security and compliance

- **P1 - SSO/OIDC** (Google, Microsoft, Okta) with domain discovery.
- **P1 - 2FA recovery codes** and passkey/WebAuthn login.
- **P2 - Redis-backed rate limits** and shared sessions for multi-instance deployments.
- **P2 - Hash-chained audit export** (CSV/JSON) with signature and retention policy.
- **P2 - Backup restore drill.** One-click restore into a scratch database with a health report.
- **P3 - SCIM provisioning**, data retention policies, legal hold.

## 7. Integrations and API

- **P1 - Public API + webhooks** for tasks, employees, evaluations and notifications.
- **P2 - Google Drive/Sheets OAuth** for direct ingestion (today it uses service credentials).
- **P2 - JSON-RPC MCP transport** so external AI agents can call the existing tools.
- **P3 - Email inbox ingestion** (IMAP) and calendar (Google/Microsoft) sync.

## 8. Language and accessibility

- **P1 - Urdu and Hindi UI** with RTL support (the team already works in Roman Urdu).
- **P2 - WCAG 2.1 AA pass**: focus states, contrast, screen-reader labels, reduced motion.
- **P3 - Per-user language preference** and translated email templates.

## 9. Business and monetization

- **P1 - Entitlements.** Plan limits (seats, storage, features) enforced in one module.
- **P2 - Billing.** Stripe/Paddle subscriptions, invoices, trial period, dunning.
- **P2 - License keys** for self-hosted paid installs.
- **P3 - Managed hosting.** Per-customer Docker workspace with backups, updates and support.

## 10. Operations

- **P1 - Monitoring.** Error tracking (Sentry) + uptime checks + disk/DB alerts.
- **P1 - Staging workspace** before production updates.
- **P2 - Zero-downtime deploy** (rolling app container behind Caddy).
- **P2 - Disaster recovery plan** with documented RPO/RTO and tested restore.
- **P3 - Multi-instance** app behind the proxy with shared rate limits/sessions.

## 11. Deliberately not planned

- Running a separate server per team member (breaks shared data and sync).
- Fully offline multi-user sync without a host (conflicts and security cannot be guaranteed).
- Storing secrets or backups in git.
