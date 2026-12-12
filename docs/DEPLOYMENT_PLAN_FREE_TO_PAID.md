# Fryday Go-Live Plan (Free First, Paid Later)

This is the simple checklist for running Fryday for your team. Keep this file with the project.

## 1. How Fryday works (one minute)

- One **workspace server** keeps all data: users, attendance, reports, audit trail.
- Many **Fryday apps** connect to it: Windows exe, web browser, PWA.
- Everyone on the team must use the **same workspace address**.
- The exe is only the app window. It is not the server.
- `localhost` works only on the computer running the server. Other team PCs need the host's LAN IP or domain.

## 2. Golden rules (never forget)

1. **One server per team.** Do not run a separate server on every PC.
2. **Server PC stays on.** Disable sleep. If it is off, the team is disconnected.
3. **Same URL for everyone.** Share one address: `http://<admin-ip>:8080` or `https://your-domain`.
4. **Backup before every update.** Test one restore before trusting backups.
5. **Never ship default secrets.** Change `SECRET_KEY`, `POSTGRES_PASSWORD`, admin password.
6. **Use HTTPS in production.** Never expose the app port `8000` or the DB port `5432/5434` to the internet.
7. **Only one Super Admin.** The system enforces this.
8. **After a server update, download the new exe** from the login page.
9. **Keep `.env` out of git.** It has secrets.
10. **Data lives on the host.** Use disk encryption and keep offsite backups.

## 3. Docker quick reference (must-have)

Prerequisites: Docker Desktop (Windows) or Docker Engine + Compose plugin.

```bash
cp .env.example .env      # then edit .env
docker compose up -d --build
docker compose ps
curl http://127.0.0.1:8080/api/health
```

| Task | Command |
|---|---|
| Logs | `docker compose logs -f app worker proxy db` |
| Update | `git pull && docker compose up -d --build` |
| Stop | `docker compose stop` |
| Start again | `docker compose start` |
| Manual backup | `docker compose exec -T worker python scripts/backup_db.py` |
| Restore (danger) | `docker compose exec -T app python scripts/restore_db.py --file <backup> --yes` |
| Rebuild only app | `docker compose up -d --build app` |

**Ports (defaults):**

| Service | Address |
|---|---|
| App (direct) | `127.0.0.1:8080` |
| Database | `127.0.0.1:5434` (never expose publicly) |
| Caddy proxy | `80`, `443` |

**Important Docker volumes:** `fryday_pgdata`, `fryday_uploads`, `fryday_backups`, `caddy_data`.
Deleting volumes deletes your data. Never run `docker compose down -v` unless you really want to erase everything.

**Minimum `.env` values:** `SECRET_KEY`, `POSTGRES_PASSWORD`, `DOMAIN`, `ACME_EMAIL`, `HTTPS_ENABLED`, `SECURE_COOKIES`, `ALLOWED_ORIGINS`, `CONFIG_ENCRYPTION_KEY`, `BACKUP_ENCRYPTION_KEY`. Leave `INITIAL_ADMIN_*` empty if you want to create the admin from the app's setup screen.

## 4. Phase 1 - Free (start here)

**Goal:** run for your own team at zero cost.

- Host: the always-on office/admin PC, or a free-tier VM.
- Address: LAN IP (`http://192.168.x.x:8080`) or localhost on the host PC.
- HTTPS: optional inside the office; required if the address is public.
- Backups: nightly local backup (worker does it) + copy the backup folder to a pen drive or second disk.
- Exe: install on team PCs, connect to the workspace address.
- Cost: **0** (only existing hardware).

Steps:

- [ ] Install Docker.
- [ ] `cp .env.example .env` and fill the minimum values.
- [ ] `docker compose up -d --build`.
- [ ] Open the app and create the admin account (setup screen) or use `INITIAL_ADMIN_*`.
- [ ] Create HR / PMO / Employee users (Users & Sessions → Invite Member).
- [ ] Install the exe on team PCs and connect them to the host address.
- [ ] Take one backup and verify the file exists.

## 5. Phase 2 - Small paid (when the team grows)

**Goal:** stay online and safe without depending on one office PC.

| Item | Rough cost | Why |
|---|---|---|
| Small VPS (2 GB RAM) | $5-10 / month | Always on, reachable from anywhere |
| Domain name | ~$10 / year | Stable `https://` address |
| Offsite backup (S3/R2/B2) | $1-3 / month | Backup survives a dead PC |
| Code signing cert | Free via SignPath (OSS) or ~$100+/year | Removes SmartScreen warnings |
| Total | ~$8-20 / month | Reliable team access |

- Move the Docker stack to the VPS (same `docker compose` commands).
- Put Caddy in front with a real domain (automatic HTTPS).
- Keep local backups + S3 offsite backups.
- Team uses the same exe, just a different workspace URL.

## 6. Phase 3 - Paid product (customers)

- Sell hosted workspaces (monthly plan) plus optional self-hosting.
- Add billing/entitlements, onboarding wizard, support, monitoring.
- Keep a free tier: 1 admin + small team, local hosting.
- Paid tier: hosting, backups, updates, more seats, priority support.

Do not start Phase 3 before Phase 1 runs daily for your own team.

## 7. Go-live checklist

Step-by-step commands ke liye: [`GO_LIVE_CHECKLIST.md`](GO_LIVE_CHECKLIST.md)

- [ ] `.env` has strong secrets (no defaults).
- [ ] `docker compose ps` shows all services healthy.
- [ ] `/api/health` returns healthy.
- [ ] Admin can sign in and change the password.
- [ ] Team members created with correct roles.
- [ ] Exe connects from one other PC.
- [ ] Backup created and copied off the host.
- [ ] Team knows the workspace URL and who to contact for access.

## 8. What NOT to do

- Do not run a separate server on every user's PC and expect team data to sync.
- Do not expose the database port to the internet.
- Do not commit `.env`, backups, uploads or the database.
- Do not use `localhost` on other PCs - it points to their own machine.
- Do not skip backups before updates.
- Do not delete Docker volumes to "fix" something.
- Do not use the default admin password in production.
