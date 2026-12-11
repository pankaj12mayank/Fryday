# Security Policy

## Supported versions

Only the latest `main` deployment is supported.

## Reporting a vulnerability

Please do **not** open a public issue for a security problem.

- Email: `security@fryday.example.com` (replace with the real address before launch)
- Include: affected endpoint or file, steps to reproduce, impact, and any payload.
- You will receive an acknowledgement within 3 business days and a status update within 10.
- We will not pursue legal action for good-faith research that respects privacy, avoids data destruction and does not disrupt other users.

## Scope

In scope: this repository and the deployed Fryday service. Out of scope: third-party dependencies (report upstream), social engineering, physical attacks and denial-of-service testing.

## Built-in controls

- Role-based access with employee self-only, PM project scope, HR directory and Super Admin full access.
- Server-tracked JWT sessions with instant revocation; CSRF double-submit protection.
- bcrypt password hashing, login lockout, optional TOTP two-factor authentication.
- Fernet-encrypted secrets at rest, masked in every API response.
- Magic-byte upload validation, parameterised SQLAlchemy queries, strict security headers.
- Full audit trail for administrative and approval actions.
- Password reset uses short-lived, single-use signed links and revokes all sessions.

## Dependency audits

Run `pip-audit` and `npm audit` before every release. Desktop npm warnings are dev-toolchain only today; re-check each release.
