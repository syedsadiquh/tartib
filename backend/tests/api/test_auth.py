"""BE-03 magic-link sign-in, session cookies and revocation."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import scheduler.api.middleware as middleware
import scheduler.api.routers.auth as auth_router
import scheduler.auth.magic_link as magic_link
import scheduler.auth.sessions as auth_sessions
from scheduler.api.app import create_app
from scheduler.clock import now, reset, set_fixed
from scheduler.config import Env
from scheduler.models import OWNER_ID, AuthSession, MagicLink

CSRF = {"X-Requested-With": "tartib"}
OWNER_EMAIL = "owner@example.test"


@pytest.fixture()
def env(monkeypatch: pytest.MonkeyPatch) -> Env:
    settings = Env(
        APP_ENV="dev",
        APP_BASE_URL="http://web.test",
        APP_SESSION_SECRET="test-session-secret",
    )
    monkeypatch.setattr(auth_sessions, "get_env", lambda: settings)
    monkeypatch.setattr(magic_link, "get_env", lambda: settings)
    monkeypatch.setattr(auth_router, "get_env", lambda: settings)
    return settings


@pytest.fixture()
def client(
    db_engine, db_session: Session, env: Env, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    del db_session
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(
        magic_link,
        "send_magic_link",
        lambda to, link, session=None: sent.append((to, link)),
    )
    monkeypatch.setattr(middleware, "SessionLocal", sessionmaker(db_engine, expire_on_commit=False))
    app = create_app()
    with TestClient(app) as test_client:
        test_client.sent_mail = sent  # type: ignore[attr-defined]
        yield test_client


def _mint(db_engine, *, email: str = OWNER_EMAIL) -> str:
    with sessionmaker(db_engine)() as session:
        token = magic_link.create(session, email=email)
        session.commit()
    assert token is not None
    return token


def test_request_answers_the_same_for_unknown_and_owner_addresses(
    client: TestClient, db_engine
) -> None:
    unknown = client.post("/api/v1/auth/magic-link", json={"email": "stranger@example.test"})
    owner = client.post("/api/v1/auth/magic-link", json={"email": OWNER_EMAIL})

    assert unknown.status_code == owner.status_code == 202
    assert unknown.json() == owner.json() == {"status": "accepted"}
    assert len(client.sent_mail) == 1  # type: ignore[attr-defined]
    to, link = client.sent_mail[0]  # type: ignore[attr-defined]
    assert to == OWNER_EMAIL
    assert "/api/v1/auth/magic-link/verify?token=" in link
    assert link.startswith("http://web.test/")
    with sessionmaker(db_engine)() as session:
        rows = session.scalars(select(MagicLink)).all()
        assert len(rows) == 1
        assert OWNER_EMAIL not in rows[0].token_hash.hex()


def test_sixth_request_in_the_hour_is_rate_limited(client: TestClient, db_engine) -> None:
    for _ in range(5):
        _mint(db_engine)

    response = client.post("/api/v1/auth/magic-link", json={"email": OWNER_EMAIL})

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "RATE_LIMITED"


def test_verify_sets_session_cookie_and_me_answers(client: TestClient, db_engine) -> None:
    token = _mint(db_engine)

    response = client.get(
        "/api/v1/auth/magic-link/verify",
        params={"token": token},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "http://web.test/"
    cookie = response.headers["set-cookie"].lower()
    assert "sid=" in cookie
    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/" in cookie
    assert "max-age=2592000" in cookie
    assert "secure" not in cookie  # dev keeps the cookie over plain HTTP

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json() == {
        "email": OWNER_EMAIL,
        "display_name": "Me",
        "has_passkey": False,
        "google_connected": False,
    }


def test_reused_and_expired_links_are_rejected(
    client: TestClient, db_engine, db_session: Session
) -> None:
    del db_session
    token = _mint(db_engine)
    assert (
        client.get(
            "/api/v1/auth/magic-link/verify", params={"token": token}, follow_redirects=False
        ).status_code
        == 303
    )

    client.cookies.clear()
    reused = client.get("/api/v1/auth/magic-link/verify", params={"token": token})
    assert reused.status_code == 401
    assert reused.json()["error"]["code"] == "MAGIC_LINK_INVALID"

    with sessionmaker(db_engine)() as session:
        expired = magic_link.create(session, email=OWNER_EMAIL)
        assert expired is not None
        row = session.get(MagicLink, auth_sessions.hash_token(expired))
        assert row is not None
        row.expires_at = now() - timedelta(minutes=1)
        session.commit()

    late = client.get("/api/v1/auth/magic-link/verify", params={"token": expired})
    assert late.status_code == 401


def test_anonymous_requests_and_mutating_cookie_requests_need_csrf(
    client: TestClient, db_engine
) -> None:
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/sessions").status_code == 401
    token = _mint(db_engine)
    client.get("/api/v1/auth/magic-link/verify", params={"token": token}, follow_redirects=False)

    without_header = client.post("/api/v1/auth/logout")
    assert without_header.status_code == 403
    assert without_header.json()["error"]["code"] == "CSRF"

    logout = client.post("/api/v1/auth/logout", headers=CSRF)
    assert logout.status_code == 200
    assert logout.json() == {"logged_out": True}
    assert client.get("/api/v1/auth/me").status_code == 401


def test_sessions_list_marks_the_current_one_and_revoke_ends_it(
    client: TestClient, db_engine, db_session: Session
) -> None:
    del db_session
    first = _mint(db_engine)
    second = _mint(db_engine)
    assert (
        client.get(
            "/api/v1/auth/magic-link/verify", params={"token": first}, follow_redirects=False
        ).status_code
        == 303
    )
    current = client.get("/api/v1/auth/sessions").json()
    assert len(current) == 1
    assert current[0]["current"] is True
    assert "token_hash" not in str(current)

    other = TestClient(client.app)
    assert (
        other.get(
            "/api/v1/auth/magic-link/verify", params={"token": second}, follow_redirects=False
        ).status_code
        == 303
    )
    listed = client.get("/api/v1/auth/sessions").json()
    assert len(listed) == 2
    other_id = next(item["id"] for item in listed if item["id"] != current[0]["id"])

    assert client.delete(f"/api/v1/auth/sessions/{other_id}", headers=CSRF).status_code == 204
    assert other.get("/api/v1/auth/me").status_code == 401
    assert client.delete(f"/api/v1/auth/sessions/{other_id}", headers=CSRF).status_code == 404
    with sessionmaker(db_engine)() as session:
        revoked = session.scalars(
            select(AuthSession).where(AuthSession.revoked_at.is_not(None))
        ).all()
        assert len(revoked) == 1


def test_swagger_documents_the_auth_operations(client: TestClient) -> None:
    schema = client.get("/api/openapi.json").json()
    paths = schema["paths"]

    assert client.get("/api/docs").status_code == 200
    assert paths["/api/v1/auth/magic-link"]["post"]["summary"] == "Request a magic sign-in link"
    assert schema["components"]["schemas"]["MagicLinkIn"]["properties"]["email"]
    assert "429" in paths["/api/v1/auth/magic-link"]["post"]["responses"]
    assert "auth" in [tag["name"] for tag in schema["tags"]]


def test_session_sliding_expiry_refreshes_once_a_day_idle(
    db_engine, env: Env, db_session: Session
) -> None:
    del db_session
    started = now()
    set_fixed(started)
    try:
        with sessionmaker(db_engine)() as session:
            token = auth_sessions.create(session, user_agent="pytest", ip="127.0.0.1")
            session.commit()
            row = auth_sessions.resolve(session, token)
            assert row is not None
            original_expiry = row.expires_at

            set_fixed(started + timedelta(hours=2))
            idle_briefly = auth_sessions.resolve(session, token)
            assert idle_briefly is not None
            assert idle_briefly.expires_at == original_expiry

            set_fixed(started + timedelta(days=2))
            extended = auth_sessions.resolve(session, token)
            assert extended is not None
            assert extended.expires_at > original_expiry
    finally:
        reset()


def test_owner_id_is_the_only_session_owner(db_engine, env: Env, db_session: Session) -> None:
    del db_session
    with sessionmaker(db_engine)() as session:
        token = auth_sessions.create(session)
        session.commit()
        row = session.scalar(
            select(AuthSession).where(AuthSession.token_hash == auth_sessions.hash_token(token))
        )
        assert row is not None
        assert row.user_id == OWNER_ID


def test_the_dev_owner_address_is_a_valid_sign_in_address() -> None:
    """D-44's placeholder must pass the schema, or a fresh install cannot sign in (D-94)."""
    from scheduler.schemas.auth import MagicLinkIn
    from scheduler.seed.defaults import DEV_OWNER_EMAIL

    assert MagicLinkIn(email=DEV_OWNER_EMAIL).email == DEV_OWNER_EMAIL


def test_a_session_token_failure_is_a_typed_500(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No ``APP_SESSION_SECRET`` means nothing can be signed; say so, do not die anonymously."""
    from scheduler.auth import magic_link, sessions

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise sessions.SessionTokenError("APP_SESSION_SECRET is required to sign auth tokens")

    monkeypatch.setattr(magic_link, "request_link", refuse)

    response = client.post("/api/v1/auth/magic-link", json={"email": OWNER_EMAIL})

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "AUTH_NOT_CONFIGURED"
    assert "APP_SESSION_SECRET" in response.json()["error"]["message"]
