"""BE-04 passkey registration, sign-in and profile management."""

from __future__ import annotations

import base64
from collections.abc import Iterator
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
import scheduler.api.routers.auth as auth_router
import scheduler.auth.magic_link as magic_link
import scheduler.auth.passkey as passkey
import scheduler.auth.sessions as auth_sessions
import scheduler.services.auth as auth_service
from scheduler.api.app import create_app
from scheduler.clock import reset, set_fixed
from scheduler.config import Env
from scheduler.models import OWNER_ID, AuditEntry, PasskeyCredential

CSRF = {"X-Requested-With": "tartib"}
OWNER_EMAIL = "owner@example.test"
CREDENTIAL_ID = b"credential-one"
PUBLIC_KEY = b"public-key-bytes"


@pytest.fixture()
def env(monkeypatch: pytest.MonkeyPatch) -> Env:
    settings = Env(
        APP_ENV="dev",
        APP_BASE_URL="http://web.test",
        APP_SESSION_SECRET="test-session-secret",
    )
    for module in (auth_sessions, magic_link, passkey, auth_router):
        monkeypatch.setattr(module, "get_env", lambda: settings)
    return settings


@pytest.fixture()
def client(
    db_engine, db_session: Session, env: Env, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    del db_session
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


def _login(client: TestClient, db_engine) -> None:
    with sessionmaker(db_engine)() as session:
        token = magic_link.create(session, email=OWNER_EMAIL)
        session.commit()
    assert token is not None
    response = client.get(
        "/api/v1/auth/magic-link/verify", params={"token": token}, follow_redirects=False
    )
    assert response.status_code == 303


def _seed_passkey(session: Session, credential_id: bytes = CREDENTIAL_ID) -> PasskeyCredential:
    row = PasskeyCredential(
        user_id=OWNER_ID,
        credential_id=credential_id,
        public_key=PUBLIC_KEY,
        sign_count=0,
        transports=["internal"],
        name="MacBook",
    )
    session.add(row)
    session.commit()
    return row


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def test_registration_options_need_a_session_and_set_the_challenge_cookie(
    client: TestClient, db_engine, db_session: Session
) -> None:
    del db_session
    assert client.post("/api/v1/auth/passkey/register/options").status_code == 401

    _login(client, db_engine)
    response = client.post("/api/v1/auth/passkey/register/options", headers=CSRF)

    assert response.status_code == 200
    options = response.json()
    assert options["rp"]["id"] == "web.test"
    assert options["user"]["name"] == OWNER_EMAIL
    assert options["challenge"]
    cookie = response.headers["set-cookie"].lower()
    assert "webauthn_challenge=" in cookie
    assert "httponly" in cookie
    assert "path=/api/v1/auth" in cookie
    assert "max-age=300" in cookie


def test_registration_options_never_invite_an_rsa_credential(
    client: TestClient, db_engine, db_session: Session
) -> None:
    """D-77: advertise EdDSA (-8) and ES256 (-7) only — the library default adds -257."""
    del db_session
    _login(client, db_engine)

    options = client.post("/api/v1/auth/passkey/register/options", headers=CSRF).json()

    algorithms = [param["alg"] for param in options["pubKeyCredParams"]]
    assert algorithms == [-8, -7]
    assert -257 not in algorithms


def test_registration_stores_metadata_only(
    client: TestClient, db_engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        passkey,
        "verify_registration_response",
        lambda **_: SimpleNamespace(
            credential_id=CREDENTIAL_ID,
            credential_public_key=PUBLIC_KEY,
            sign_count=0,
        ),
    )
    _login(client, db_engine)
    client.post("/api/v1/auth/passkey/register/options", headers=CSRF)

    response = client.post(
        "/api/v1/auth/passkey/register/verify",
        json={"credential": {"response": {"transports": ["internal"]}}, "name": "  MacBook  "},
        headers=CSRF,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "MacBook"
    assert body["last_used_at"] is None
    assert "credential_id" not in body and "public_key" not in body
    with sessionmaker(db_engine)() as session:
        row = session.scalar(select(PasskeyCredential))
        assert row is not None
        assert row.credential_id == CREDENTIAL_ID
        assert row.transports == ["internal"]


def test_registration_requires_a_live_challenge_and_rejects_duplicates(
    client: TestClient, db_engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    _login(client, db_engine)
    missing = client.post(
        "/api/v1/auth/passkey/register/verify",
        json={"credential": {}, "name": "Laptop"},
        headers=CSRF,
    )
    assert missing.status_code == 400
    assert missing.json()["error"]["code"] == "PASSKEY_CHALLENGE_INVALID"

    client.post("/api/v1/auth/passkey/register/options", headers=CSRF)
    with pytest.raises(passkey.ChallengeInvalid):
        passkey.unsign_challenge("forged.value.signature")

    monkeypatch.setattr(
        passkey,
        "verify_registration_response",
        lambda **_: SimpleNamespace(
            credential_id=CREDENTIAL_ID,
            credential_public_key=PUBLIC_KEY,
            sign_count=0,
        ),
    )
    client.post("/api/v1/auth/passkey/register/options", headers=CSRF)
    first = client.post(
        "/api/v1/auth/passkey/register/verify",
        json={"credential": {}, "name": "Laptop"},
        headers=CSRF,
    )
    assert first.status_code == 201
    client.post("/api/v1/auth/passkey/register/options", headers=CSRF)
    duplicate = client.post(
        "/api/v1/auth/passkey/register/verify",
        json={"credential": {}, "name": "Laptop again"},
        headers=CSRF,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "CONFLICT_PASSKEY_EXISTS"


def test_login_options_list_credentials_and_verify_issues_a_session(
    client: TestClient, db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    del db_session
    with sessionmaker(db_engine)() as session:
        _seed_passkey(session)

    options = client.post("/api/v1/auth/passkey/login/options")
    assert options.status_code == 200
    listed = options.json()["allowCredentials"]
    assert [item["id"] for item in listed] == [_b64(CREDENTIAL_ID)]
    assert client.cookies.get("webauthn_challenge") is not None

    monkeypatch.setattr(
        passkey,
        "verify_authentication_response",
        lambda **_: SimpleNamespace(new_sign_count=7),
    )
    verified = client.post(
        "/api/v1/auth/passkey/login/verify",
        json={"credential": {"rawId": _b64(CREDENTIAL_ID)}},
    )

    assert verified.status_code == 200
    assert verified.json()["email"] == OWNER_EMAIL
    assert "sid=" in verified.headers["set-cookie"].lower()
    assert client.get("/api/v1/auth/me").status_code == 200
    with sessionmaker(db_engine)() as session:
        row = session.scalar(select(PasskeyCredential))
        assert row is not None
        assert row.sign_count == 7
        assert row.last_used_at is not None


def test_unknown_credential_and_failed_assertion_are_401(
    client: TestClient, db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    del db_session
    client.post("/api/v1/auth/passkey/login/options")
    unknown = client.post(
        "/api/v1/auth/passkey/login/verify",
        json={"credential": {"rawId": _b64(b"not-registered")}},
    )
    assert unknown.status_code == 401
    assert unknown.json()["error"]["code"] == "PASSKEY_UNKNOWN"

    with sessionmaker(db_engine)() as session:
        _seed_passkey(session)

    def _reject(**_):
        raise passkey.AuthenticationFailed("This passkey could not be verified.")

    monkeypatch.setattr(passkey, "verify_authentication_response", _reject)
    client.post("/api/v1/auth/passkey/login/options")
    rejected = client.post(
        "/api/v1/auth/passkey/login/verify",
        json={"credential": {"rawId": _b64(CREDENTIAL_ID)}},
    )
    assert rejected.status_code == 401
    assert rejected.json()["error"]["code"] == "PASSKEY_INVALID"


def test_last_passkey_can_only_go_when_email_login_exists(
    client: TestClient, db_engine, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    del db_session
    _login(client, db_engine)
    with sessionmaker(db_engine)() as session:
        row = _seed_passkey(session)
        passkey_id = str(row.id)

    monkeypatch.setattr(auth_service, "email_is_configured", lambda: False)
    blocked = client.delete(f"/api/v1/auth/passkeys/{passkey_id}", headers=CSRF)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "LAST_LOGIN_METHOD"

    monkeypatch.setattr(auth_service, "email_is_configured", lambda: True)
    assert client.delete(f"/api/v1/auth/passkeys/{passkey_id}", headers=CSRF).status_code == 204
    assert client.delete(f"/api/v1/auth/passkeys/{passkey_id}", headers=CSRF).status_code == 404
    with sessionmaker(db_engine)() as session:
        assert session.scalars(select(PasskeyCredential)).all() == []


def test_challenge_cookie_expires_after_five_minutes(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    del db_session
    signed = passkey.sign_challenge(b"challenge")
    set_fixed(passkey.now() + timedelta(minutes=6))
    try:
        with pytest.raises(passkey.ChallengeInvalid, match="expired"):
            passkey.unsign_challenge(signed)
    finally:
        reset()


def test_patch_me_renames_and_audits(client: TestClient, db_engine, db_session: Session) -> None:
    del db_session
    _login(client, db_engine)

    response = client.patch("/api/v1/auth/me", json={"display_name": "Syed"}, headers=CSRF)

    assert response.status_code == 200
    assert response.json()["display_name"] == "Syed"
    with sessionmaker(db_engine)() as session:
        audit = session.scalar(select(AuditEntry).where(AuditEntry.action == "rename"))
        assert audit is not None
        assert audit.before == {"display_name": "Me"}
        assert audit.after == {"display_name": "Syed"}


def test_swagger_documents_the_passkey_operations(client: TestClient) -> None:
    schema = client.get("/api/openapi.json").json()
    paths = schema["paths"]

    assert paths["/api/v1/auth/passkey/register/options"]["post"]["summary"] == (
        "Start passkey registration"
    )
    assert paths["/api/v1/auth/passkey/login/verify"]["post"]["summary"] == (
        "Finish passkey sign-in"
    )
    assert "PasskeyOut" in schema["components"]["schemas"]
    assert "409" in paths["/api/v1/auth/passkeys/{passkey_id}"]["delete"]["responses"]
    assert "201" in paths["/api/v1/auth/passkey/register/verify"]["post"]["responses"]
