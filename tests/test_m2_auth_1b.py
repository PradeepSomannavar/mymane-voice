"""Acceptance tests for M2 Deliverable 1b: Google OIDC, password recovery, themes, recording RBAC."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from apps.api.main import app
from apps.api.onboarding import (
    VerifiedGoogleIdentity,
    get_db,
    get_google_verifier,
    get_now,
    get_reset_dispatcher,
    verify_google_claims,
)
from packages.database.models import Base


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "m2_1b.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    clock = {"now": datetime(2026, 12, 23, 14, 0, tzinfo=UTC)}
    google_tokens: dict[str, VerifiedGoogleIdentity] = {}
    dispatched: list[tuple[str, str]] = []

    def _db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_google_verifier] = lambda: lambda tok: google_tokens[tok]
    app.dependency_overrides[get_reset_dispatcher] = lambda: (
        lambda email, tok: dispatched.append((email, tok))
    )
    app.dependency_overrides[get_now] = lambda: clock["now"]
    monkeypatch.setenv("MYMANE_ALLOWED_EMAIL_DOMAINS", "mymane.in")

    client = TestClient(app, base_url="http://127.0.0.1:8000")
    try:
        yield client, clock, google_tokens, dispatched
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_google_oidc_claims_validation():
    good = verify_google_claims(
        {
            "aud": "client-123",
            "iss": "https://accounts.google.com",
            "sub": "sub-1",
            "email": "owner@mymane.in",
            "email_verified": "true",
        },
        "client-123",
    )
    assert good == VerifiedGoogleIdentity("sub-1", "owner@mymane.in", True)

    with pytest.raises(HTTPException) as bad_aud:
        verify_google_claims(
            {"aud": "other", "iss": "https://accounts.google.com", "sub": "1", "email": "a@b.c"},
            "client-123",
        )
    assert bad_aud.value.status_code == 401

    with pytest.raises(HTTPException) as bad_iss:
        verify_google_claims(
            {"aud": "client-123", "iss": "https://evil.example", "sub": "1", "email": "a@b.c"},
            "client-123",
        )
    assert bad_iss.value.status_code == 401


def test_password_recovery_flow_and_session_revocation(env):
    client, clock, _, dispatched = env
    owner = client.post(
        "/api/onboarding/bootstrap",
        json={
            "email": "owner@mymane.in",
            "full_name": "Owner",
            "password": "OldOwnerPassword!123",
        },
    ).json()
    old_session = owner["sessionToken"]

    # Unknown or pending email never dispatches a recovery token and does not leak existence.
    assert (
        client.post(
            "/api/auth/password-reset/request", json={"email": "nobody@mymane.in"}
        ).status_code
        == 200
    )
    assert dispatched == []

    # Active owner requests reset -> receives single-use token; second request replaces first.
    assert (
        client.post(
            "/api/auth/password-reset/request", json={"email": "owner@mymane.in"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/auth/password-reset/request", json={"email": "owner@mymane.in"}
        ).status_code
        == 200
    )
    assert len(dispatched) == 2
    replaced_tok, active_tok = dispatched[0][1], dispatched[1][1]

    assert (
        client.post(
            "/api/auth/password-reset/confirm",
            json={"token": replaced_tok, "new_password": "NewOwnerPassword!456"},
        ).status_code
        == 410
    )

    # Confirming recovery updates password and revokes all existing sessions.
    confirmed = client.post(
        "/api/auth/password-reset/confirm",
        json={"token": active_tok, "new_password": "NewOwnerPassword!456"},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["revokedSessions"] >= 1
    assert client.get("/api/auth/me", headers=_auth(old_session)).status_code == 401

    # Reusing the recovery token fails.
    assert (
        client.post(
            "/api/auth/password-reset/confirm",
            json={"token": active_tok, "new_password": "AnotherPassword!789"},
        ).status_code
        == 410
    )

    # Old password fails, new password succeeds.
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "owner@mymane.in", "password": "OldOwnerPassword!123"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "owner@mymane.in", "password": "NewOwnerPassword!456"},
        ).status_code
        == 200
    )

    # Expired reset token rejected.
    client.post("/api/auth/password-reset/request", json={"email": "owner@mymane.in"})
    exp_tok = dispatched[-1][1]
    clock["now"] = clock["now"] + timedelta(minutes=61)
    assert (
        client.post(
            "/api/auth/password-reset/confirm",
            json={"token": exp_tok, "new_password": "LatePassword!123"},
        ).status_code
        == 410
    )


def test_equal_permissions_for_linked_methods_recording_rbac_and_themes(env):
    client, _, google_tokens, _ = env
    owner_tok = client.post(
        "/api/onboarding/bootstrap",
        json={
            "email": "owner@mymane.in",
            "full_name": "Owner",
            "password": "OwnerPassword!123",
        },
    ).json()["sessionToken"]

    # Create QA and Sales employees.
    qa_inv = client.post(
        "/api/admin/employees",
        headers=_auth(owner_tok),
        json={"email": "qa@mymane.in", "full_name": "QA Lead", "role": "qa"},
    ).json()["invitation"]["token"]
    sales_inv = client.post(
        "/api/admin/employees",
        headers=_auth(owner_tok),
        json={"email": "sales@mymane.in", "full_name": "Sales Rep", "role": "sales"},
    ).json()["invitation"]["token"]

    qa_pw_tok = client.post(
        "/api/onboarding/activate/password",
        json={"token": qa_inv, "password": "QaPassword!123"},
    ).json()["sessionToken"]
    sales_tok = client.post(
        "/api/onboarding/activate/password",
        json={"token": sales_inv, "password": "SalesPassword!123"},
    ).json()["sessionToken"]

    # Link Google to QA employee and verify equal recording permissions on both methods.
    google_tokens["qa-google"] = VerifiedGoogleIdentity("sub-qa", "qa@mymane.in", True)
    assert (
        client.post(
            "/api/auth/link-method",
            headers=_auth(qa_pw_tok),
            json={"confirm": True, "google_id_token": "qa-google"},
        ).status_code
        == 200
    )
    qa_gg_tok = client.post("/api/auth/google", json={"id_token": "qa-google"}).json()[
        "sessionToken"
    ]

    # Recording playback allowed for owner and QA (both password and Google), denied for sales.
    assert client.get("/api/recordings/rec-1/access", headers=_auth(owner_tok)).status_code == 200
    assert client.get("/api/recordings/rec-1/access", headers=_auth(qa_pw_tok)).status_code == 200
    assert client.get("/api/recordings/rec-1/access", headers=_auth(qa_gg_tok)).status_code == 200
    assert client.get("/api/recordings/rec-1/access", headers=_auth(sales_tok)).status_code == 403

    # Per-employee theme choices persist independently.
    assert (
        client.patch(
            "/api/auth/me/theme", headers=_auth(owner_tok), json={"theme": "Dark"}
        ).status_code
        == 200
    )
    assert (
        client.patch(
            "/api/auth/me/theme", headers=_auth(sales_tok), json={"theme": "System"}
        ).status_code
        == 200
    )
    assert (
        client.get("/api/auth/me", headers=_auth(owner_tok)).json()["employee"]["themePreference"]
        == "Dark"
    )
    assert (
        client.get("/api/auth/me", headers=_auth(sales_tok)).json()["employee"]["themePreference"]
        == "System"
    )
    assert (
        client.get("/api/auth/me", headers=_auth(qa_pw_tok)).json()["employee"]["themePreference"]
        == "Light"
    )
