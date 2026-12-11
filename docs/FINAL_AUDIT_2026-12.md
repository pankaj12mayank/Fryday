# Fryday Final Audit - 2026-12

Audit perspectives: Senior QA · Product Analyst · Business Analyst · Senior Developer.
Scope: the full repository at commit `5cd9d6d` plus the follow-up fixes in this cycle.

## 1. Verification evidence

| Gate | Result |
|---|---|
| Pytest (20 modules) | 97 passed |
| Ruff | All checks passed |
| Mypy | No issues in 65 source files |
| JS syntax (`node --check`, all app/native scripts) | Passed |
| API surface | 125 paths / 150 operations |
| Browser QA (Playwright, desktop + 390 px mobile) | All roles, no page errors, no horizontal overflow |
| Offline QA | App shell loads offline, queued mutation replays on reconnect, owner scoping holds |
| Deployment | Docker app + worker rebuilt; all containers healthy; `/api/health` connected |

## 2. Findings fixed in this cycle

### Correctness and data integrity

1. **Challenge XP was not awarded for most admin actions.** Only settings updates and backup creation fed the mission engine, so admin missions stayed at 0. User management, MCP tokens, schedules, log clearing, backup restore/delete and config changes now record `admin_action`.
2. **Duplicate badge insert.** Sessions run with autoflush disabled, so two badge checks in one request could insert the same badge twice and fail the transaction. `_check_badges` now flushes pending badges.
3. **Upload batches stuck on `partial`.** Preserved duplicates were counted as failures forever. Status now derives from saved rows: `processed` (all matched), `partial` (unmatched rows remain), `skipped` (nothing new saved). Resolving the queue recalculates the batch.
4. **Empty commits reported success.** Scrum/HRMS/EOD commits with zero saved rows now return 422, while an intentional "keep existing records" commit is a successful no-op.
5. **Approval flow could double-decide.** Duplicate HR/PMO decisions, missing rejection remarks, skipped gates and terminal monthly states are now rejected with clear 409/400 responses.
6. **Desktop `FRYDAY_URL` was ignored.** `prepare-config.js` wrote to `scripts/config.json` while the app reads the root `config.json`. Fixed and verified.
7. **Login flashed on refresh.** A stored session now shows the loader while `/api/auth/me` validates instead of painting the login form first.
8. **Sidebar streak chip only existed on Today.** Challenge stats are cached and rendered on every sidebar rebuild.

### Security and least privilege

9. **HR could open the Admin area.** HR no longer has the Admin entry; Config Center, Users, Activity, MCP and Smart Assist render 403 for HR. Super Admin and PMO retain access.
10. **MCP token lifecycle.** Tokens can be revoked and now permanently deleted (`DELETE /api/mcp/tokens/{id}`, audited); built-in tools remain available by default.
11. **Backup and upload deletion.** Both require a role check and confirmation; signed-off batches stay locked with a visible reason.

### Product and UX

12. **Dead download options.** The macOS native entry was removed everywhere (endpoint, dialog, docs, CI); Android uses the PWA. Windows is the only native package, and it is only linked when it exists.
13. **Duplicate configuration surfaces.** SMTP now lives once under Notifications; MCP token settings point to MCP Center.
14. **Quick actions clutter** removed from Today for all roles.
15. **Today cockpit** redesigned with a 3D hero, KPI cards and theme-aware charts for staff and employees.
16. **Challenges card** redesigned (streak, level, XP bar, daily + weekly missions, progress bars) with a levels/resets explanation in the drawer.
17. **Employee matching** now searches the whole scoped directory by name, code, email or department, marks same-name employees and suggests a match when unambiguous.
18. **Connection tests** are one per source with inline results, and always report the real backend outcome.
19. **Stale UI after deploy.** The service worker cache version is bumped per release so clients pick up new assets.
20. **No self-service password recovery.** Added a single-use, 30-minute signed reset link (email), generic responses to prevent account enumeration, and full session revocation on reset.
21. **No public discovery surface.** Added SEO/GEO essentials: descriptive metadata, Open Graph/Twitter cards, a generated social image, JSON-LD (SoftwareApplication + FAQ), `robots.txt`, `sitemap.xml` and `llms.txt`.

## 3. Open risks

| Severity | Risk | Recommendation |
|---|---|---|
| High | The Windows installer is unsigned because no certificate is available in the repository | Set `CSC_LINK` / `CSC_KEY_PASSWORD` (CI secrets) and rebuild; an EV certificate is best for SmartScreen |
| Medium | Desktop npm dependencies report audit warnings (electron-builder toolchain, dev-only) | Re-run `npm audit` before each release; update electron-builder when patched |
| Medium | MCP is a REST-style tool API (`/tools`, `/tools/call`), not JSON-RPC MCP | Document the adapter, or implement a JSON-RPC/SSE transport |
| Medium | MCP rate limiting is in-memory per process | Move to Redis if multiple workers serve MCP |
| Medium | Google Drive "test connection" validates credential format only | Add the OAuth consent flow to make it a live check |
| Medium | `/api/auth/forgot-password` has no per-IP rate limit | Add a limiter (Redis/slowapi) before public launch |
| Low | New accounts are admin-created; email verification is not implemented | Add it with self-serve signup |
| Low | Backups live on the host volume unless external storage is configured | Configure S3/external backup storage for disaster recovery |
| Low | Browser E2E checks are manual (Playwright scripts, not in CI) | Add a CI Playwright job for the critical flows |
| Low | Tests default to SQLite | Keep `TEST_DATABASE_URL` on PostgreSQL in CI (already supported) |

## 4. User isolation assessment

- **Employee** accounts resolve to their own linked profile only (`scoped_employee_ids`), and `/api/employees` returns just that profile.
- **Project Manager** access is limited to assigned projects and their employees; MCP tokens inherit the same scope.
- **HR** has directory-wide access but no Admin area after this cycle.
- **Super Admin** is unrestricted and limited to one account by policy.
- Secrets are encrypted at rest (Fernet) and masked in every response; AI context is aggregate-only by design.
- Sessions are server-tracked JWTs with instant revocation, and active sessions cannot be cleared from the Activity log.

No cross-role data leak was found in the tested flows. Continuous verification is recommended as new endpoints are added.

## 5. Future scope

1. Signed Windows installer with auto-update (`electron-updater`).
2. JSON-RPC/SSE MCP transport plus a client setup wizard.
3. Google Drive OAuth and a real Drive connectivity test.
4. Redis-backed rate limits and conflict-safe offline sync.
5. Playwright E2E suite in CI covering all four roles.
6. Challenge seasons, configurable mission catalog and team tournaments.
7. Optional native Android/iOS packages if store distribution is ever required (removed by request in this cycle).
8. 2FA recovery codes and SSO/OIDC.
9. Hash-chained, exportable audit trail.
10. Per-department evaluation templates and approval SLAs.

## 6. Business summary

The platform now has a consistent single source of truth for configuration, honest status reporting, a role-safe admin boundary and a verified offline/native path. The remaining high-priority business risk is installer trust (code signing), which is a certificate purchase rather than a code change.
