"""Outgoing mail. Without an SMTP server a message becomes a file in the ``outbox`` folder of the runtime
directory, which only people with access to that computer can read."""

from __future__ import annotations

import re
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

from backend.core.config import get_backend_settings
from shared.config import get_settings

TIMEOUT_SECONDS = 15


def sends_email() -> bool:
    return bool(get_backend_settings().smtp_host)


def outbox() -> Path:
    return get_settings().runtime_dir / "outbox"


def send(to: str, subject: str, text: str) -> None:
    if sends_email():
        _send_by_smtp(to, subject, text)
    else:
        _save(to, subject, text)


def _send_by_smtp(to: str, subject: str, text: str) -> None:
    settings = get_backend_settings()
    message = EmailMessage()
    message["From"] = settings.smtp_from or settings.smtp_username
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    context = ssl.create_default_context()  # checks the certificate and the host name
    if settings.smtp_security == "ssl":
        server: smtplib.SMTP = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS, context=context
        )
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=TIMEOUT_SECONDS)
    with server:
        if settings.smtp_security == "starttls":
            server.starttls(context=context)
        if settings.smtp_username:
            server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(message)


def _save(to: str, subject: str, text: str) -> None:
    """One file per address, replaced by the next message, so that the folder cannot fill up."""
    folder = outbox()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{re.sub(r'[^A-Za-z0-9@._+-]', '_', to)}.txt"  # an address may contain "/"
    path.touch(mode=0o600)
    path.write_text(f"To: {to}\nSubject: {subject}\n\n{text}", encoding="utf-8")
