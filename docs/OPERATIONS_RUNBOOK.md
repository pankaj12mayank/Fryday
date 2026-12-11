# Operations Runbook

For deploys, backups, incidents and key rotation. Commands assume Docker Compose from the repository root.

## 1. Deploy / update

```powershell
git pull
docker compose up -d --build app worker
docker compose ps
```

Verify:

```powershell
curl http://localhost:8080/api/health
```

Expected: `{"status":"healthy","database":"connected",...}`.

The `app` container runs migrations on start (`RUN_MIGRATIONS=true`). The image bakes the code, so a rebuild is required after every change - editing files on the host does not affect running containers.

## 2. Rollback

```powershell
git checkout <last-good-commit>
docker compose up -d --build app worker
```

Database migrations are forward-only: restore a backup if a schema rollback is required.

## 3. Backups and restore

Create (Admin -> Backup & Restore, or API):

```powershell
curl -X POST http://localhost:8080/api/backups -H "Authorization: Bearer <SA_TOKEN>"
```

Verify a backup file exists in the `fryday_backups` volume, download it, and keep an off-host copy (S3 or another machine). Monthly restore drill:

```powershell
curl -X POST http://localhost:8080/api/backups/<filename>/restore -H "Authorization: Bearer <SA_TOKEN>"
```

Restore replaces data - do it on a staging deployment first.

## 4. Key rotation

| Secret | Where | Action |
|---|---|---|
| `SECRET_KEY` | environment | Rotate during a maintenance window; all sessions are invalidated |
| SMTP password | Config Center -> Notifications | Update and run Test connection |
| Drive / inbox secrets | Config Center -> Data Sources | Update and run Test connection |
| AI provider keys | Config Center -> Smart Assist | Replace or deactivate the provider |
| MCP tokens | Admin -> MCP | Revoke or delete compromised tokens |
| TLS certificate | Caddy | Automatic via ACME; verify the domain resolves |

Never commit secrets. `.env` is gitignored.

## 5. Incident response

1. Confirm impact with `/api/health`, container status and logs:
   ```powershell
   docker compose logs --tail=200 app
   ```
2. Contain: revoke sessions/tokens, rotate keys, block the source IP at Caddy if needed.
3. Preserve evidence: export the audit log and copy the database backup before changes.
4. Recover: restore a known-good backup or deploy the last-good commit.
5. Learn: record the incident in `docs/`, notify affected customers within the legal window, and add a regression test.

Fatal errors are stored as `SYSTEM_ERROR` audit entries with a request ID - search them in Activity & Logs.

## 6. Monitoring checklist (daily/weekly)

- `/api/health` and the status of all containers.
- Disk space for Postgres, uploads and backups.
- Latest successful backup timestamp.
- Error rate in Activity & Logs (Errors tab) and the worker log.
- Certificate expiry (Caddy handles renewal; verify the site loads over HTTPS).
- Failed login attempts and lockouts.

## 7. Common failures

| Symptom | Check |
|---|---|
| App unhealthy | `docker compose logs app`, database reachable, migrations |
| 502 from Caddy | app container running? port 8000 exposed internally? |
| Emails not sent | SMTP settings + Test connection; provider app password |
| Upload fails | file type/size, disk space, magic-byte validation |
| Login loop | browser storage cleared? service worker update: hard refresh |
| Slow queries | Postgres indexes, `docker stats`, backup size |

## 8. Scaling

- One app container is enough for the target customer size. Add more only behind a shared rate-limit store (Redis).
- The worker must stay a single instance for the scheduler.
- Move Postgres to a managed service for automatic backups and failover.
- Serve large downloads through Caddy/object storage rather than the app process.
