"""
Transactional Email Seam for Invitations & Password Resets.
Provides two adapters behind `EmailSender`: `SmtpEmailSender` (production/dev)
and `InMemoryEmailSender` (hermetic test double).
"""

import asyncio
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage as MimeEmailMessage
from typing import Protocol

import structlog

from src.core.config import settings

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class EmailPayload:
    to_email: str
    subject: str
    text_body: str
    html_body: str | None = None


class EmailSender(Protocol):
    async def send(self, payload: EmailPayload) -> None: ...


class SmtpEmailSender:
    """Delivers transactional emails via SMTP (runs blocking smtplib in a thread)."""

    async def send(self, payload: EmailPayload) -> None:
        if not settings.SMTP_HOST:
            if settings.ENVIRONMENT in ("staging", "production"):
                raise RuntimeError("SMTP_HOST must be configured in staging/production to send emails.")
            logger.info(
                "SMTP_HOST not configured; skipping outbound email in non-production",
                to_email=payload.to_email,
                subject=payload.subject,
            )
            return

        msg = MimeEmailMessage()
        msg["Subject"] = payload.subject
        msg["From"] = settings.SMTP_FROM
        msg["To"] = payload.to_email
        msg.set_content(payload.text_body)
        if payload.html_body:
            msg.add_alternative(payload.html_body, subtype="html")

        await asyncio.to_thread(self._send_sync, msg)

    def _send_sync(self, msg: MimeEmailMessage) -> None:
        host = settings.SMTP_HOST or ""
        with smtplib.SMTP(host, settings.SMTP_PORT, timeout=15) as client:
            if settings.SMTP_USE_TLS:
                client.starttls()
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                client.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            client.send_message(msg)


class InMemoryEmailSender:
    """Hermetic in-memory test adapter capturing outbound emails."""

    def __init__(self) -> None:
        self.sent: list[EmailPayload] = []

    async def send(self, payload: EmailPayload) -> None:
        self.sent.append(payload)


_email_sender: EmailSender | None = None


def get_email_sender() -> EmailSender:
    global _email_sender
    if _email_sender is None:
        _email_sender = SmtpEmailSender()
    return _email_sender


def set_email_sender(sender: EmailSender | None) -> None:
    global _email_sender
    _email_sender = sender


def build_invitation_email(
    *,
    to_email: str,
    full_name: str,
    workspace_name: str,
    raw_token: str,
) -> EmailPayload:
    base = settings.FRONTEND_BASE_URL.rstrip("/")
    invite_url = f"{base}/invite/accept?token={raw_token}"
    subject = f"Invitación a {workspace_name} en Enterprise CRM"
    text_body = (
        f"Hola {full_name},\n\n"
        f"Te invitaron a unirte al espacio de trabajo {workspace_name}.\n"
        f"Activa tu cuenta aquí (token válido por {settings.INVITATION_EXPIRE_HOURS} horas):\n"
        f"{invite_url}\n"
    )
    return EmailPayload(to_email=to_email, subject=subject, text_body=text_body)


def build_password_reset_email(
    *,
    to_email: str,
    full_name: str,
    raw_token: str,
) -> EmailPayload:
    base = settings.FRONTEND_BASE_URL.rstrip("/")
    reset_url = f"{base}/reset-password?token={raw_token}"
    subject = "Restablecer contraseña — Enterprise CRM"
    text_body = (
        f"Hola {full_name},\n\n"
        f"Usa el siguiente enlace para restablecer tu contraseña (válido por "
        f"{settings.PASSWORD_RESET_EXPIRE_MINUTES} minutos):\n"
        f"{reset_url}\n"
    )
    return EmailPayload(to_email=to_email, subject=subject, text_body=text_body)
