# Fryday MCP Server

Fryday exposes a role-scoped MCP-style tool API over the existing service layer. It does **not** bypass services, RBAC, or project scoping.

## Endpoint

- Base: `/api/mcp`
- Auth: `Authorization: Bearer <MCP_TOKEN>`
- MCP tokens are separate from user login JWTs.

## Token Management (Super Admin / Project Manager)

Create token:

```bash
curl -X POST https://<domain>/api/mcp/tokens \
  -H "Authorization: Bearer <USER_JWT>" \
  -H "Content-Type: application/json" \
  -d '{"name":"pm-assistant","user_id":2,"description":"Claude Desktop","expires_in_days":90,"rate_limit_per_minute":30}'
```

Response includes the raw `token` once. Store it securely.

List tokens:

```bash
curl https://<domain>/api/mcp/tokens -H "Authorization: Bearer <USER_JWT>"
```

- Super Admin: sees all tokens.
- Project Manager: sees only tokens they created.

Revoke token:

```bash
curl -X POST https://<domain>/api/mcp/tokens/<id>/revoke \
  -H "Authorization: Bearer <USER_JWT>"
```

Delete a token permanently:

```bash
curl -X DELETE https://<domain>/api/mcp/tokens/<id> \
  -H "Authorization: Bearer <USER_JWT>"
```

Deleting a token only removes that access key. The built-in MCP tools stay available by default.

## Tool Discovery

```bash
curl https://<domain>/api/mcp/tools \
  -H "Authorization: Bearer <MCP_TOKEN>"
```

## Tool Call

```bash
curl -X POST https://<domain>/api/mcp/tools/call \
  -H "Authorization: Bearer <MCP_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"name":"get_missing_eods","arguments":{"target_date":"2026-12-04"}}'
```

## Available Tools

| Tool | Roles | Mode | Notes |
|---|---|---:|---|
| `get_missing_eods` | SA, PM, HR | Read | Missing EODs for date; PM scoped to own projects. |
| `get_daily_pulse_summary` | SA, PM, HR | Read | KPI summary + top exceptions; scoped. |
| `get_exceptions` | SA, PM, HR | Read | Daily discrepancies/attention items; scoped. |
| `trace_employee_monthly_evidence` | SA, PM, HR | Read | Requires `employee_id`; optional `period_month`. Enforces employee scope. |
| `draft_report` | SA, PM, HR | Read | Draft-only report preview. No export/email side effects. |
| `run_daily_pulse` | SA, PM, HR | Write | **Requires `confirm=true`**. Computes daily pulse only for in-scope employees. |
| `get_config` | SA, PM | Read | Sanitized settings only; secrets/passwords/tokens/webhooks redacted. |
| `health_check` | SA, PM, HR | Read | DB/service health probe. |

## Safety Rules

- **Service-layer only**: tools call existing dashboard/report/scoring/settings services.
- **Same RBAC/scope as web app**: PM tokens only see PM-owned/assigned projects and their assigned employees.
- **Write confirmation**: write tools require explicit `confirm=true`; otherwise `400`.
- **No dangerous tools**: no delete, restore, user/role/password change, or raw SQL tools.
- **Rate limiting**: per-token in-memory limit (default 30/min, configurable per token).
- **Audit logging**: every tool call/result/error/confirm-denial and token create/revoke/delete is written to `audit_logs`.

## Example: Confirmed Write

```bash
curl -X POST https://<domain>/api/mcp/tools/call \
  -H "Authorization: Bearer <MCP_TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"name":"run_daily_pulse","arguments":{"target_date":"2026-12-04","confirm":true}}'
```

Without `confirm:true`, the call is refused and audited as `MCP_TOOL_DENIED_CONFIRM`.

## Recommended Deployment Notes

- Issue tokens per user/integration and set expiry.
- Revoke tokens immediately when no longer needed.
- Keep Fryday behind HTTPS (Caddy/proxy).
- Monitor `audit_logs` for `MCP_TOOL_*` and `MCP_TOKEN_*` actions.
