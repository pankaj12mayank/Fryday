# Fryday Deployment Guide

One-command production deployment for Fryday using Docker Compose: `app` (FastAPI), `db` (PostgreSQL 16), `worker` (APScheduler/nightly backups), and `proxy` (Caddy with automatic HTTPS).

## What you get

- **One command**: `docker compose up -d --build`
- **Automatic HTTPS**: Caddy + Let's Encrypt (real domain) or local TLS/internal for localhost
- **Automatic DB migrations**: app runs `alembic upgrade head` on startup
- **Nightly encrypted backups**: worker executes `nightly_backup` (2:00 AM cron by default), creates encrypted `.zip.enc`, uploads to S3-compatible storage when configured, prunes old local/S3 backups
- **Restore script**: `scripts/restore_db.py` (local or `--from-s3`)
- **Health checks**: all services have Docker healthchecks

## Files

- `docker-compose.yml` - app/db/worker/proxy stack
- `Dockerfile` - multi-stage, small runtime, non-root `app` user
- `entrypoint.sh` - waits for DB, runs migrations, starts role (`app|worker|backup`)
- `Caddyfile` - automatic HTTPS reverse proxy
- `.env.example` - documented production variables
- `scripts/backup_db.py` - manual/one-shot backup
- `scripts/restore_db.py` - restore from local/S3
- `scripts/worker.py` - dedicated scheduler worker
- `.github/workflows/ci-deploy.yml` - tests, build/push image, optional SSH deploy

---

## 1) Prerequisites

- Docker Engine + Docker Compose plugin (`docker compose version`)
- A domain pointing to your server public IP (for automatic public HTTPS)
- Ports 80/443 open (and 22 for SSH)
- For S3 backups: Cloudflare R2 or Backblaze B2 bucket + access keys

---

## 2) One-command deployment (any Docker host)

```bash
git clone <your-repo-url> fryday
cd fryday
cp .env.example .env
# Edit .env: SECRET_KEY, POSTGRES_PASSWORD, DOMAIN, ACME_EMAIL, INITIAL_ADMIN_*, backup keys
docker compose up -d --build
docker compose ps
curl -fsS http://localhost:8080/api/health
```

> `app` is bound to `127.0.0.1:8080` by default; public traffic should go through Caddy on 80/443.

### First login

- Open `https://<DOMAIN>`
- Login with `INITIAL_ADMIN_EMAIL` / `INITIAL_ADMIN_PASSWORD` from `.env`
- Change the admin password immediately.

---

## 3) Exact steps: 2 GB VPS (Ubuntu/Debian)

Tested target: 2GB RAM / 1-2 vCPU / 25GB+ SSD. Works on DigitalOcean, Hetzner, Vultr, Linode, etc.

### 3.1 Provision & DNS

1. Create Ubuntu 22.04/24.04 VPS (2 GB RAM).
2. Add DNS `A` record: `fryday.example.com -> <VPS_PUBLIC_IP>`.
3. Open firewall: `22/tcp`, `80/tcp`, `443/tcp`.

### 3.2 Install Docker

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git ufw
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
newgrp docker
docker --version
docker compose version
```

### 3.3 Configure firewall

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable
sudo ufw status
```

### 3.4 Deploy Fryday

```bash
git clone <your-repo-url> /opt/fryday
cd /opt/fryday
cp .env.example .env
```

Edit `.env` (minimum required):

```env
ENVIRONMENT=production
DOMAIN=fryday.example.com
ACME_EMAIL=you@example.com
SECRET_KEY=<openssl rand -hex 32>
CONFIG_ENCRYPTION_KEY=<python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())">
BACKUP_ENCRYPTION_KEY=<another-fernet-key>
POSTGRES_PASSWORD=<strong-password>
INITIAL_ADMIN_EMAIL=admin@fryday.example.com
INITIAL_ADMIN_PASSWORD=<strong-password>
ALLOWED_ORIGINS=https://fryday.example.com
SECURE_COOKIES=true
HTTPS_ENABLED=true
```

Generate secrets:

```bash
openssl rand -hex 32
docker run --rm python:3.11-slim python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Start:

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f --tail=100 app
```

### 3.5 Verify

```bash
docker compose ps
curl -fsS https://fryday.example.com/api/health
docker compose exec -T app alembic current
```

### 3.6 2GB VPS tuning notes

- Compose uses 4 services but they are lightweight; Postgres + app + worker + caddy fit on 2GB for small teams.
- Add 2GB swap if needed:

```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

- Keep `APP_BIND_PORT=127.0.0.1:8080` and expose only Caddy publicly.

---

## 4) Exact steps: Oracle Cloud Always Free

Target: OCI Ampere A1 (Always Free, up to 4 OCPU/24GB total - pick 1 OCPU/2GB or more) or VM.Standard.E2.1.Micro (1GB; may be tight). Recommended: **A1.Flex 1 OCPU / 6GB** or at least 2GB.

### 4.1 Create instance

1. OCI Console → Compute → Instances → Create Instance.
2. Image: Ubuntu 22.04/24.04.
3. Shape: `VM.Standard.A1.Flex` (Always Free eligible). 1 OCPU, 2-6GB RAM.
4. Add your SSH public key.
5. Ensure VCN subnet has public IP and route to Internet Gateway.

### 4.2 OCI network security (important)

In OCI VCN Security List / NSG, add ingress rules:
- TCP 22 (SSH) from your IP
- TCP 80 from 0.0.0.0/0
- TCP 443 from 0.0.0.0/0

### 4.3 OS firewall (Ubuntu on OCI uses iptables/ufw)

```bash
sudo apt-get update && sudo apt-get install -y ufw git curl
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw --force enable
# OCI images may also need iptables rules opened; if ports still blocked:
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save || true
```

### 4.4 Install Docker & deploy

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
newgrp docker
git clone <your-repo-url> ~/fryday
cd ~/fryday
cp .env.example .env
# edit .env with real DOMAIN, secrets, passwords, S3 backup config
docker compose up -d --build
docker compose ps
curl -fsS https://<your-domain>/api/health
```

### 4.5 Oracle Always Free notes

- A1 capacity can be scarce; retry different AD/region or use E2.Micro for testing only.
- Attach block volume for backups if desired; Docker volumes are fine for small installs.
- Set DNS A record to instance public IP. Caddy will obtain Let's Encrypt cert automatically once ports 80/443 reachable.

---

## 5) Nightly encrypted S3 backups (R2/B2)

### 5.1 Configure `.env`

```env
BACKUP_ENCRYPTION_KEY=<fernet-key>
BACKUP_RETENTION_DAYS=30
BACKUP_S3_RETENTION_DAYS=30
BACKUP_S3_ENDPOINT_URL=https://<account>.r2.cloudflarestorage.com
BACKUP_S3_ACCESS_KEY_ID=...
BACKUP_S3_SECRET_ACCESS_KEY=...
BACKUP_S3_BUCKET=fryday-backups
BACKUP_S3_REGION=auto
BACKUP_S3_PREFIX=fryday-backups
```

### 5.2 How it runs

- `worker` service runs APScheduler and syncs enabled DB schedules.
- Default `nightly_backup` schedule is `0 2 * * *` (2:00 AM). It creates a local backup, encrypts to `.zip.enc` when `BACKUP_ENCRYPTION_KEY` is set, uploads to S3, and prunes old local/S3 backups.
- Manual run:

```bash
docker compose exec -T worker python scripts/backup_db.py
# or via API as Super Admin
curl -X POST https://<domain>/api/backups -H "Authorization: Bearer <token>"
```

### 5.3 Cloudflare R2 quick config

- Create R2 bucket, generate S3 API token with object read/write for that bucket.
- Endpoint: `https://<accountid>.r2.cloudflarestorage.com`, region `auto`.

### 5.4 Backblaze B2 quick config

- Create bucket, create application key with read/write.
- Endpoint: `https://s3.<region>.backblazeb2.com`, region e.g. `us-west-002`.

---

## 6) Restore script + documented restore test

### Restore from local

```bash
# list backups
docker compose exec -T app python -c "from app.services.backup_service import list_database_backups; import json; print(json.dumps(list_database_backups(), indent=2))"

# restore (DESTRUCTIVE - replaces DB contents)
docker compose exec -T app python scripts/restore_db.py --file Fryday_backup_YYYYMMDD_HHMMSS.zip.enc --yes
```

### Restore from S3

```bash
docker compose exec -T app python scripts/restore_db.py --file Fryday_backup_YYYYMMDD_HHMMSS.zip.enc --from-s3 --yes
# or latest
docker compose exec -T app python scripts/restore_db.py --latest --from-s3 --yes
```

### Documented restore test (run on staging before production)

1. **Create backup**: `docker compose exec -T worker python scripts/backup_db.py` and note filename.
2. **Create canary data**: login and create a record (or insert a test setting via API).
3. **Restore backup**: `docker compose exec -T app python scripts/restore_db.py --file <backup> --yes`.
4. **Verify canary is gone** and pre-backup data is present.
5. **Verify integrity**: `curl -fsS http://localhost:8080/api/health` and login.
6. **Record result** in ops log with backup filename, timestamp, operator, and pass/fail.

This proves the archive decrypts, checksums validate, and FK-ordered restore works.

---

## 7) GitHub Actions CI/CD

Workflow: `.github/workflows/ci-deploy.yml`

- **On PR/push**: installs deps, runs `pytest -q`.
- **On push to main/master**: builds Docker image, pushes to GHCR (`ghcr.io/<owner>/<repo>`).
- **Optional deploy**: if `DEPLOY_SSH_HOST`, `DEPLOY_SSH_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_PATH` secrets are set, SSHes into server and runs `git pull && docker compose up -d --build`.

Required GitHub secrets for deploy:

| Secret | Description |
|---|---|
| `DEPLOY_SSH_HOST` | VPS/OCI public IP or hostname |
| `DEPLOY_SSH_USER` | SSH user (e.g. `ubuntu`) |
| `DEPLOY_SSH_KEY` | Private SSH key |
| `DEPLOY_PATH` | Path to repo on server (e.g. `/opt/fryday`) |
| `DEPLOY_PORT` | Optional SSH port, default 22 |

---

## 8) Operations

```bash
# Status / logs
docker compose ps
docker compose logs -f app worker proxy db

# Update
git pull
docker compose up -d --build

# DB shell
docker compose exec db psql -U $POSTGRES_USER -d $POSTGRES_DB

# Manual backup
docker compose exec -T worker python scripts/backup_db.py

# Restore test
docker compose exec -T app python scripts/restore_db.py --file <file> --yes

# Clean rebuild (DESTRUCTIVE - wipes volumes)
docker compose down -v
docker compose up -d --build
```

## 9) Security checklist

- [ ] Change `SECRET_KEY`, `CONFIG_ENCRYPTION_KEY`, `BACKUP_ENCRYPTION_KEY`
- [ ] Change `POSTGRES_PASSWORD` and `INITIAL_ADMIN_PASSWORD`
- [ ] Set `DOMAIN`, `ALLOWED_ORIGINS`, `SECURE_COOKIES=true`, `HTTPS_ENABLED=true`
- [ ] Keep DB port bound to localhost (`DB_BIND_PORT=127.0.0.1:5434`)
- [ ] Configure S3 backup credentials and run a restore test
- [ ] Enable firewall (only 22/80/443 public)
- [ ] Rotate admin password after first login
