"""SMTP delivery for magic links and notifications (IN-13).

The transport is the standard library's :mod:`smtplib`, so no extra dependency ships.
Mail goes to ``SMTP_HOST:SMTP_PORT``; local development points that at Mailpit
(``localhost:1025``). STARTTLS is negotiated when the server advertises it — Mailpit
does not, so dev stays plaintext, while a real provider is upgraded before login.

A blank ``SMTP_HOST`` means "email is not configured": :func:`send_email` then raises
:class:`EmailNotConfigured` and the caller (BE-03's magic-link route) answers with the
console fallback instead of pretending the mail went out.

The password itself is read from the encrypted store when a ``session`` is passed
(D-18 keeps UI-entered credentials out of the environment); otherwise the
``SMTP_PASSWORD`` environment value is the fallback.
"""

from __future__ import annotations

import smtplib
from email.message import EmailMessage

from sqlalchemy.orm import Session

from scheduler.config import Env, get_env
from scheduler.constants import MAGIC_LINK_TTL_MIN, SMTP_TIMEOUT_SEC
from scheduler.services import secrets as secret_store

#: Exact line BE-03 logs when SMTP is missing (05-integrations, IN-13).
NOT_CONFIGURED_MESSAGE = "SMTP not configured — use scheduler-cli login-link"

_MAGIC_LINK_SUBJECT = "Your Tartib sign-in link"
_MAGIC_LINK_TEXT = """\
Use this link to sign in to Tartib:

{link}

It expires in {minutes} minutes and can be used once. If you did not ask to sign in,
ignore this message — your account is unchanged.
"""
_MAGIC_LINK_HTML = """\
<p>Use this link to sign in to Tartib:</p>
<p><a href="{link}">{link}</a></p>
<p>It expires in {minutes} minutes and can be used once. If you did not ask to sign
in, ignore this message — your account is unchanged.</p>
"""


class EmailNotConfigured(RuntimeError):
    """No SMTP host is set, so mail cannot leave this process."""


class EmailDeliveryError(RuntimeError):
    """The SMTP server refused or dropped the connection."""


def is_configured(env: Env | None = None) -> bool:
    """True when an SMTP host is set; blank disables email on purpose."""
    return bool((env or get_env()).SMTP_HOST.strip())


def _password(session: Session | None, env: Env) -> str:
    """Prefer the encrypted store, then the environment fallback."""
    if session is not None:
        stored = secret_store.get(session, "smtp_password")
        if stored:
            return stored
    return env.SMTP_PASSWORD


def send_email(
    to: str,
    subject: str,
    body_text: str,
    *,
    body_html: str | None = None,
    session: Session | None = None,
    env: Env | None = None,
) -> None:
    """Send one message, upgrading to STARTTLS and authenticating when available."""
    env = env or get_env()
    host = env.SMTP_HOST.strip()
    if not host:
        raise EmailNotConfigured(NOT_CONFIGURED_MESSAGE)

    message = EmailMessage()
    message["From"] = env.SMTP_FROM
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body_text)
    if body_html is not None:
        message.add_alternative(body_html, subtype="html")

    password = _password(session, env)
    try:
        with smtplib.SMTP(host, env.SMTP_PORT, timeout=SMTP_TIMEOUT_SEC) as smtp:
            smtp.ehlo()
            if smtp.has_extn("starttls"):
                smtp.starttls()
                smtp.ehlo()
            if env.SMTP_USER:
                smtp.login(env.SMTP_USER, password)
            smtp.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        raise EmailDeliveryError(f"SMTP delivery to {host}:{env.SMTP_PORT} failed") from exc


def send_magic_link(
    to: str, link: str, *, session: Session | None = None, env: Env | None = None
) -> None:
    """Deliver the one-time sign-in link composed with its TTL (BE-03)."""
    minutes = MAGIC_LINK_TTL_MIN
    send_email(
        to,
        _MAGIC_LINK_SUBJECT,
        _MAGIC_LINK_TEXT.format(link=link, minutes=minutes),
        body_html=_MAGIC_LINK_HTML.format(link=link, minutes=minutes),
        session=session,
        env=env,
    )
