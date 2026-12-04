"""SMTP email sending and template rendering using Config Center settings."""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from typing import Any

from sqlalchemy.orm import Session

from app.services.settings_service import get_settings_map


def _render(template: str, context: dict[str, Any]) -> str:
    out = template or ""
    for k, v in (context or {}).items():
        out = out.replace("{{" + k + "}}", str(v))
        out = out.replace("{{ " + k + " }}", str(v))
    return out


def get_smtp_config(db: Session) -> dict[str, Any]:
    m = get_settings_map(db)
    port_raw = m.get("smtp_port", "587")
    port = int(str(port_raw)) if not isinstance(port_raw, dict) else 587
    def _s(key: str, default: str = "") -> str:
        v = m.get(key, default)
        return v if isinstance(v, str) else default
    return {
        "host": _s("smtp_host", "smtp.gmail.com"),
        "port": port,
        "user": _s("smtp_user", ""),
        "password": _s("smtp_password", ""),
        "from": _s("smtp_from", "") or _s("smtp_user", "") or "no-reply@fryday.local",
        "enabled": str(m.get("notification_email_enabled", "true")).lower() in {"1", "true", "yes", "on"},
    }


def send_email(db: Session, *, to: str | list[str], subject: str, html_body: str, text_body: str | None = None) -> dict[str, Any]:
    cfg = get_smtp_config(db)
    if not cfg["enabled"]:
        return {"sent": False, "skipped": True, "reason": "Email notifications disabled in settings."}
    if not cfg["user"] or not cfg["password"]:
        return {"sent": False, "skipped": True, "reason": "SMTP credentials not configured."}

    recipients = [to] if isinstance(to, str) else list(to)
    recipients = [r.strip() for r in recipients if r and str(r).strip()]
    if not recipients:
        return {"sent": False, "skipped": True, "reason": "No recipients."}

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg["from"]
    msg["To"] = ", ".join(recipients)
    if text_body:
        msg.set_content(text_body)
        msg.add_alternative(html_body or text_body, subtype="html")
    else:
        plain = (html_body or "").replace("<br/>", "\n").replace("<br>", "\n")
        # very small fallback
        import re
        plain = re.sub("<[^<]+?>", "", plain)
        msg.set_content(plain or subject)
        msg.add_alternative(html_body or plain, subtype="html")

    context = ssl.create_default_context()
    with smtplib.SMTP(cfg["host"], cfg["port"], timeout=20) as server:
        server.starttls(context=context)
        server.login(cfg["user"], cfg["password"])
        server.send_message(msg)
    return {"sent": True, "recipients": recipients}


def send_template_email(db: Session, *, template_key_prefix: str, to: str | list[str], context: dict[str, Any]) -> dict[str, Any]:
    m = get_settings_map(db)
    subject_tpl = m.get(f"email_template_{template_key_prefix}_subject", "")
    body_tpl = m.get(f"email_template_{template_key_prefix}_body", "")
    subject = _render(str(subject_tpl), context)
    body = _render(str(body_tpl), context)
    return send_email(db, to=to, subject=subject or f"Fryday {template_key_prefix}", html_body=body)
