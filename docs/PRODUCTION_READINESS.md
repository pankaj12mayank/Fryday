# Production Readiness Checklist

Status: `[x]` done in the product · `[~]` needs your decision/credentials · `[ ]` roadmap.
Full commercial plan: [PRODUCT_LAUNCH_AND_MONETIZATION.md](PRODUCT_LAUNCH_AND_MONETIZATION.md).

## Security

- [x] Role-based access, project scoping, employee self-only scope
- [x] bcrypt hashing, login lockout, optional TOTP 2FA, session revocation
- [x] CSRF protection, security headers, upload magic-byte validation
- [x] Encrypted secrets at rest, masked in responses
- [x] Audit trail for admin, approval and auth actions
- [x] Password reset with single-use links and session revocation
- [x] `SECURITY.md` disclosure policy
- [~] Code-signing certificate for the Windows installer (`CSC_LINK` / `CSC_KEY_PASSWORD`)
- [ ] External penetration test before enterprise sales
- [ ] Rate limiting for `/api/auth/forgot-password` (needs Redis or slowapi)

## Reliability and operations

- [x] Dockerized app + worker + Postgres + Caddy proxy
- [x] Health endpoint with DB and storage checks
- [x] Backup create/download/restore/delete with SHA-256 verification
- [x] Operations runbook (`OPERATIONS_RUNBOOK.md`)
- [x] Graceful fatal-error capture as `SYSTEM_ERROR`
- [~] Off-host backup storage configured in your environment
- [~] Monitoring/alerting account (Sentry/UptimeRobot)
- [~] Production domain and HTTPS certificate

## Product

- [x] 97 automated tests, ruff, mypy and JS checks
- [x] Role-safe navigation and 403 guards
- [x] Installable PWA with offline queue
- [x] Windows desktop app 1.1.0
- [x] Password reset
- [~] Email verification for new accounts
- [~] Onboarding wizard / demo workspace
- [ ] Self-serve signup

## Commercial

- [~] Pricing validated with 10 customer interviews
- [~] Payment provider account (Razorpay/Stripe)
- [~] Legal entity, GST and bank account
- [~] Terms, Privacy Policy and DPA reviewed by counsel (templates provided)
- [ ] Plan limits and billing entitlements in the app
- [~] Trial agreement and pilot contract
- [ ] Customer support inbox and status page

## Launch surface

- [x] README, operation-flow diagram, audit and launch docs
- [x] SEO/GEO basics: metadata, OG image, JSON-LD, robots, sitemap, llms.txt
- [~] Public marketing pages (`/features`, `/pricing`, `/solutions`, `/blog`) for real organic traffic
- [~] Analytics account and Search Console verification
- [~] Demo video and sales deck
