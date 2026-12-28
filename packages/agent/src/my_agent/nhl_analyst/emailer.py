"""SMTP email helper for weekly and monthly NHL analyst reports.

Big-picture role:
    Extracted from `nhl_analyst.analyst` so weekly and monthly workflows share one
    email publisher without private imports. Kept independent of `nhl_betting.notes`
    so `packages/agent` remains installable standalone.

Dependencies:
    - Callers: `my_agent.nhl_analyst.analyst`, `my_agent.nhl_analyst.monthly`.
"""

from __future__ import annotations

import os
import smtplib
import ssl
from email.message import EmailMessage


def send_analyst_email(
    date_iso: str,
    report_markdown: str,
    *,
    subject_prefix: str = "NHL Edge & Refinement Weekly Report",
) -> None:
    """Publish a Markdown analyst report over SMTP using SSL or STARTTLS."""
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
    smtp_username = os.getenv("SMTP_USERNAME", "").strip()
    smtp_password = os.getenv("SMTP_PASSWORD", "").strip()
    email_from = os.getenv("EMAIL_FROM", "").strip() or smtp_username
    recipients = [addr.strip() for addr in os.getenv("EMAIL_TO", "").split(",") if addr.strip()]
    use_ssl = os.getenv("SMTP_USE_SSL", "").strip().lower() in {"1", "true", "yes", "on"} or (
        smtp_port == 465
    )

    if not smtp_host or not email_from or not recipients:
        raise ValueError(
            "SMTP_HOST, EMAIL_FROM (or SMTP_USERNAME), and EMAIL_TO are required for --send-email."
        )

    msg = EmailMessage()
    msg["Subject"] = f"{subject_prefix} - {date_iso}"
    msg["From"] = email_from
    msg["To"] = ", ".join(recipients)
    msg.set_content(report_markdown)

    ssl_context = ssl.create_default_context()
    if use_ssl:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30, context=ssl_context) as server:
            if smtp_username and smtp_password:
                server.login(smtp_username, smtp_password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
            server.ehlo()
            server.starttls(context=ssl_context)
            server.ehlo()
            if smtp_username and smtp_password:
                server.login(smtp_username, smtp_password)
            server.send_message(msg)
