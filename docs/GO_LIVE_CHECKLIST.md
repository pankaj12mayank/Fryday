# Fryday Go-Live Checklist (Windows / LAN first)

Follow this in order. Commands assume the project is at `M:\GUC\Fryday` and Docker Desktop is running.

## 0. Secrets in `.env` (never commit)

`.env` lives in the project root and is git-ignored. It is **not** part of the repo.

```powershell
# Generate values (one time)
python -c "import secrets; print(secrets.token_hex(32))"                                   # SECRET_KEY
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"  # CONFIG_ENCRYPTION_KEY
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"  # BACKUP_ENCRYPTION_KEY
```

`.env`:

```env
SECRET_KEY=<64 hex chars>
CONFIG_ENCRYPTION_KEY=<fernet key>
BACKUP_ENCRYPTION_KEY=<fernet key>
```

Apply: `docker compose up -d app worker`

**Warning:** changing `SECRET_KEY` signs everybody out. Changing `CONFIG_ENCRYPTION_KEY` (or `SECRET_KEY` while the config key is unset) makes stored secrets unreadable. Re-encrypt them first:

```python
# Run from the project root with the DB up and NEW_CONFIG_KEY set.
import base64, hashlib, os
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, text
from app.core.config import get_settings

old = Fernet(base64.urlsafe_b64encode(hashlib.sha256(get_settings().SECRET_KEY.encode()).digest()))
new = Fernet(os.environ["NEW_CONFIG_KEY"].encode())
engine = create_engine("postgresql+psycopg2://fryday:<db-password>@127.0.0.1:5434/fryday")
with engine.begin() as conn:
    for key, value in conn.execute(text("select key, value from system_settings where is_secret and coalesce(value,'') <> ''")):
        conn.execute(text("update system_settings set value=:v where key=:k"),
                     {"v": new.encrypt(old.decrypt(value.encode())).decode(), "k": key})
```

## 1. Verify the deployment

```powershell
docker compose ps
curl.exe -fsS http://127.0.0.1:8080/api/health
docker exec fryday-app-1 python -c "from app.core.config import get_settings; s=get_settings(); print('custom key:', not s.SECRET_KEY.startswith('Fryday-dev-secret'))"
```

Create a fresh backup before inviting the team:

```powershell
docker compose exec -T worker python scripts/backup_db.py
```

## 2. Users sign in again

Key rotation invalidates old sessions. Everyone signs in once with their new password.

- Admin: `admin@teampulse.com` (change the password immediately).
- Team: Admin -> Users & Sessions -> **Invite Member** -> role -> copy the one-time link -> send privately.
- Invited member opens the link, sets their own password, and is in.

## 3. Install the app on team PCs

- Download `Fryday-Setup-Windows.exe` from the login page (**Download or install app**) or the GitHub release.
- Install and open. It finds the local workspace automatically.
- On another PC, enter the workspace address (next section).
- PWA alternative: open the workspace in Chrome/Edge and choose **Install app**.

## 4. Share the workspace address

On the server PC:

```powershell
Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } | Select-Object InterfaceAlias, IPAddress
```

Team address: `http://<LAN-IP>:8080` (for example `http://192.168.1.134:8080`).

Allow the port once (private network only):

```powershell
New-NetFirewallRule -DisplayName "Fryday 8080" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow -Profile Private
```

Also:

- Disable sleep on the server PC (Power settings).
- Give it a fixed IP (router DHCP reservation) so the address does not change.

## 5. Admin security

- Change the admin password (top bar -> 👤).
- Enable 2FA (Config Center -> Security).
- Change the database password (do all three steps together):

```powershell
# 1) pick a strong value, 2) change it in Postgres, 3) put the same value in .env
docker exec fryday-db-1 psql -U fryday -d fryday -c "ALTER USER fryday WITH PASSWORD 'NEW-STRONG-PASSWORD';"
# add POSTGRES_PASSWORD=NEW-STRONG-PASSWORD to .env
docker compose up -d app worker
curl.exe -fsS http://127.0.0.1:8080/api/health
```

If the health check fails, put the old password back in `.env` and restart.

## 6. HTTPS / public access (optional)

Only needed when the team connects from outside the office.

1. Point a domain (A record) at your public IP.
2. Forward ports 80 and 443 on the router (never 8080 or 5434).
3. `.env`:

```env
DOMAIN=fryday.yourcompany.com
ACME_EMAIL=admin@yourcompany.com
HTTPS_ENABLED=true
SECURE_COOKIES=true
ALLOWED_ORIGINS=https://fryday.yourcompany.com
APP_BASE_URL=https://fryday.yourcompany.com
```

4. `docker compose up -d proxy app`
5. Open `https://fryday.yourcompany.com` (Caddy gets the certificate automatically).

## 7. Backups

- Nightly backup runs at 02:00 through the worker (`Fryday_backup_*.zip.enc`).
- Copy backups off the PC (pen drive or S3-compatible storage).
- Test one restore before you rely on it (restore now takes an automatic safety backup first).

## 8. Updating later

```powershell
git pull
docker compose up -d --build
# then download the new exe from the login page on each PC
```

## 9. Rollback

```powershell
git checkout <previous-tag>
docker compose up -d --build
# if data is wrong: Admin -> Backup & Restore (a safety backup is taken automatically)
```

## 10. Final sign-off

- [ ] `.env` has non-default `SECRET_KEY`, `CONFIG_ENCRYPTION_KEY`, `BACKUP_ENCRYPTION_KEY`
- [ ] `docker compose ps` all healthy + `/api/health` OK
- [ ] Fresh encrypted backup created and copied off the PC
- [ ] Admin password changed + 2FA enabled
- [ ] Database password changed
- [ ] `1.7.0` exe installed on team PCs (or PWA installed)
- [ ] Team can reach `http://<LAN-IP>:8080` from another PC
- [ ] Firewall rule added, sleep disabled, IP fixed
- [ ] Invite links work (member sets own password)
- [ ] Everyone signed in again after key rotation
- [ ] (Public only) HTTPS domain works, 8080/5434 not exposed

## Known caveat

The Windows installer is not code-signed yet, so SmartScreen may show a warning: **More info -> Run anyway**. SignPath CI is ready once a certificate is approved.
