"""IN-13 SMTP delivery: STARTTLS, credential precedence and the unconfigured path."""

from __future__ import annotations

import smtplib
from typing import Any

import pytest

import scheduler.integrations.email as email
import scheduler.services.secrets as secrets_module
from scheduler.config import Env


class FakeSmtp:
    """Records the SMTP conversation so the test can assert the protocol order."""

    instances: list[FakeSmtp] = []
    extensions: tuple[str, ...] = ()
    fail_on_send: Exception | None = None

    def __init__(self, host: str, port: int, timeout: int) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.calls: list[str] = []
        self.logins: list[tuple[str, str]] = []
        self.messages: list[Any] = []
        FakeSmtp.instances.append(self)

    def __enter__(self) -> FakeSmtp:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.calls.append("quit")

    def ehlo(self) -> None:
        self.calls.append("ehlo")

    def has_extn(self, name: str) -> bool:
        self.calls.append(f"has_extn:{name}")
        return name in self.extensions

    def starttls(self) -> None:
        self.calls.append("starttls")

    def login(self, user: str, password: str) -> None:
        self.calls.append("login")
        self.logins.append((user, password))

    def send_message(self, message: Any) -> None:
        self.calls.append("send_message")
        if FakeSmtp.fail_on_send is not None:
            raise FakeSmtp.fail_on_send
        self.messages.append(message)


def _env(**overrides: Any) -> Env:
    values = {
        "SMTP_HOST": "localhost",
        "SMTP_PORT": 1025,
        "SMTP_USER": "",
        "SMTP_PASSWORD": "",
        "SMTP_FROM": "tartib@localhost",
    }
    values.update(overrides)
    return Env(**values)


@pytest.fixture(autouse=True)
def fake_smtp(monkeypatch: pytest.MonkeyPatch) -> type[FakeSmtp]:
    FakeSmtp.instances = []
    FakeSmtp.extensions = ()
    FakeSmtp.fail_on_send = None
    monkeypatch.setattr(email.smtplib, "SMTP", FakeSmtp)
    return FakeSmtp


def test_blank_host_reports_the_console_fallback() -> None:
    assert email.is_configured(_env(SMTP_HOST="   ")) is False
    assert email.is_configured(_env()) is True
    with pytest.raises(email.EmailNotConfigured, match="scheduler-cli login-link"):
        email.send_email("owner@example.test", "subject", "body", env=_env(SMTP_HOST=""))
    assert FakeSmtp.instances == []


def test_mailpit_gets_plain_smtp_and_the_composed_message() -> None:
    env = _env()
    email.send_email(
        "owner@example.test",
        "hello",
        "plain body",
        body_html="<p>plain body</p>",
        env=env,
    )

    smtp = FakeSmtp.instances[0]
    assert (smtp.host, smtp.port) == ("localhost", 1025)
    assert "starttls" not in smtp.calls
    assert smtp.logins == []
    message = smtp.messages[0]
    assert message["From"] == "tartib@localhost"
    assert message["To"] == "owner@example.test"
    assert "plain body" in message.as_string()
    assert "<p>plain body</p>" in message.as_string()


def test_starttls_is_negotiated_and_credentials_are_sent_when_configured() -> None:
    FakeSmtp.extensions = ("starttls",)
    env = _env(SMTP_USER="mailer", SMTP_PASSWORD="env-password")

    email.send_email("owner@example.test", "hello", "body", env=env)

    smtp = FakeSmtp.instances[0]
    calls = [call for call in smtp.calls if call != "has_extn:starttls"]
    assert calls[:3] == ["ehlo", "starttls", "ehlo"]
    assert smtp.logins == [("mailer", "env-password")]


def test_the_encrypted_store_password_beats_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    FakeSmtp.extensions = ("starttls",)
    monkeypatch.setattr(secrets_module, "get", lambda session, name: "stored-password")
    env = _env(SMTP_USER="mailer", SMTP_PASSWORD="env-password")

    email.send_email("owner@example.test", "hello", "body", session=object(), env=env)  # type: ignore[arg-type]

    assert FakeSmtp.instances[0].logins == [("mailer", "stored-password")]


def test_a_refused_connection_becomes_a_delivery_error() -> None:
    FakeSmtp.fail_on_send = smtplib.SMTPServerDisconnected("connection lost")

    with pytest.raises(email.EmailDeliveryError, match="localhost:1025"):
        email.send_email("owner@example.test", "hello", "body", env=_env())


def test_magic_link_mail_carries_its_ttl_and_link() -> None:
    link = "http://localhost:3000/api/v1/auth/magic-link/verify?token=abc"

    email.send_magic_link("owner@example.test", link, env=_env())

    message = FakeSmtp.instances[0].messages[0]
    assert message["Subject"] == "Your Tartib sign-in link"
    plain = message.get_body(preferencelist=("plain",))
    assert plain is not None
    text = plain.get_content()
    assert link in text
    assert "15 minutes" in text
