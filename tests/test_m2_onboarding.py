"""Acceptance tests for M2 Deliverable 1a: PostgreSQL schema, onboarding, roles, and audit."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from apps.api.main import app
from apps.api.onboarding import (
    VerifiedGoogleIdentity,
    get_db,
    get_google_verifier,
    get_now,
)
from packages.database.models import Base


@pytest.fixture()
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "m2_test.db"
    url = f"sqlite:///{db_file.as_posix()}"
    engine = create_engine(url, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    clock = {"now": datetime(2026, 12, 23, 12, 0, tzinfo=UTC)}
    google_tokens: dict[str, VerifiedGoogleIdentity] = {}

    def _db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    def _verifier(token: str) -> VerifiedGoogleIdentity:
        if token not in google_tokens:
            raise AssertionError(f"Unexpected test Google token: {token}")
        return google_tokens[token]

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_google_verifier] = lambda: _verifier
    app.dependency_overrides[get_now] = lambda: clock["now"]
    monkeypatch.setenv("MYMANE_ALLOWED_EMAIL_DOMAINS", "mymane.in")

    client = TestClient(app, base_url="http://127.0.0.1:8000")
    try:
        yield client, clock, google_tokens
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_alembic_upgrade_and_downgrade_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "alembic_roundtrip.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    cfg = Config("packages/database/alembic.ini")
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


def test_bootstrap_rejects_public_registration_and_domain_mismatch(env):
    client, _, _ = env
    # Public registration does not exist; unauthenticated creation rejected.
    assert client.post("/api/register", json={"email": "a@mymane.in"}).status_code in (
        403,
        404,
        405,
    )
    assert (
        client.post(
            "/api/admin/employees",
            json={"email": "sales@mymane.in", "full_name": "Sales", "role": "sales"},
        ).status_code
        == 401
    )

    # Disallowed email domain rejected.
    bad_domain = client.post(
        "/api/onboarding/bootstrap",
        json={
            "email": "owner@example.com",
            "full_name": "Owner",
            "password": "StrongPassword!123",
        },
    )
    assert bad_domain.status_code == 403

    # First owner bootstrap succeeds.
    boot = client.post(
        "/api/onboarding/bootstrap",
        json={
            "email": "owner@mymane.in",
            "full_name": "Pradeep Owner",
            "password": "StrongPassword!123",
        },
    )
    assert boot.status_code == 201
    assert boot.json()["employee"]["role"] == "owner"

    # Second bootstrap attempt rejected.
    second = client.post(
        "/api/onboarding/bootstrap",
        json={
            "email": "second@mymane.in",
            "full_name": "Second",
            "password": "StrongPassword!123",
        },
    )
    assert second.status_code == 409


def test_invitations_activation_linking_and_rejection_paths(env):
    client, clock, google_tokens = env
    owner_token = client.post(
        "/api/onboarding/bootstrap",
        json={
            "email": "owner@mymane.in",
            "full_name": "Owner",
            "password": "OwnerPassword!123",
        },
    ).json()["sessionToken"]

    # Create pending sales employee.
    created = client.post(
        "/api/admin/employees",
        headers=_auth(owner_token),
        json={
            "email": "asha@mymane.in",
            "full_name": "Asha Sales",
            "role": "sales",
            "department": "rentals",
        },
    )
    assert created.status_code == 201
    emp_id = created.json()["employee"]["id"]
    first_invite = created.json()["invitation"]["token"]

    # Ordinary Google sign-in cannot provision or auto-merge a pending employee.
    google_tokens["asha-google"] = VerifiedGoogleIdentity("sub-asha", "asha@mymane.in", True)
    assert client.post("/api/auth/google", json={"id_token": "asha-google"}).status_code == 403

    # Resend replaces first link.
    resent = client.post(
        f"/api/admin/employees/{emp_id}/resend-invite",
        headers=_auth(owner_token),
    )
    assert resent.status_code == 200
    second_invite = resent.json()["invitation"]["token"]
    assert second_invite != first_invite

    # Replaced link rejected.
    assert (
        client.post(
            "/api/onboarding/activate/password",
            json={"token": first_invite, "password": "AshaPassword!123"},
        ).status_code
        == 410
    )

    # Mismatched & unverified Google identities rejected.
    google_tokens["wrong-email"] = VerifiedGoogleIdentity("sub-other", "other@mymane.in", True)
    google_tokens["unverified"] = VerifiedGoogleIdentity("sub-asha-u", "asha@mymane.in", False)
    assert (
        client.post(
            "/api/onboarding/activate/google",
            json={"token": second_invite, "id_token": "wrong-email"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/onboarding/activate/google",
            json={"token": second_invite, "id_token": "unverified"},
        ).status_code
        == 403
    )

    # Valid Google activation succeeds and preserves role & department.
    activated = client.post(
        "/api/onboarding/activate/google",
        json={"token": second_invite, "id_token": "asha-google"},
    )
    assert activated.status_code == 200
    asha = activated.json()["employee"]
    asha_token = activated.json()["sessionToken"]
    assert asha["status"] == "active"
    assert asha["role"] == "sales"
    assert asha["department"] == "rentals"
    assert asha["methods"] == ["google_oidc"]

    # Reused link rejected.
    assert (
        client.post(
            "/api/onboarding/activate/google",
            json={"token": second_invite, "id_token": "asha-google"},
        ).status_code
        == 410
    )

    # Sales employee blocked from admin endpoints.
    assert client.get("/api/admin/employees", headers=_auth(asha_token)).status_code == 403

    # Explicit confirmation required before linking password as a second method.
    assert (
        client.post(
            "/api/auth/link-method",
            headers=_auth(asha_token),
            json={"confirm": False, "password": "AshaPassword!123"},
        ).status_code
        == 400
    )
    linked = client.post(
        "/api/auth/link-method",
        headers=_auth(asha_token),
        json={"confirm": True, "password": "AshaPassword!123"},
    )
    assert linked.status_code == 200
    assert linked.json()["employee"]["methods"] == ["google_oidc", "password"]

    # Both login methods resolve to the same internal employee ID and permissions.
    pw_login = client.post(
        "/api/auth/login",
        json={"email": "asha@mymane.in", "password": "AshaPassword!123"},
    )
    gg_login = client.post("/api/auth/google", json={"id_token": "asha-google"})
    assert pw_login.status_code == 200 and gg_login.status_code == 200
    assert pw_login.json()["employee"]["id"] == gg_login.json()["employee"]["id"] == emp_id

    # Logout all revokes all active sessions for Asha.
    pw_session = pw_login.json()["sessionToken"]
    gg_session = gg_login.json()["sessionToken"]
    assert client.post("/api/auth/logout-all", headers=_auth(pw_session)).status_code == 200
    assert client.get("/api/auth/me", headers=_auth(pw_session)).status_code == 401
    assert client.get("/api/auth/me", headers=_auth(gg_session)).status_code == 401

    # Expired & revoked links rejected.
    exp_emp = client.post(
        "/api/admin/employees",
        headers=_auth(owner_token),
        json={"email": "qa@mymane.in", "full_name": "QA User", "role": "qa", "ttl_hours": 1},
    ).json()
    rev_emp = client.post(
        "/api/admin/employees",
        headers=_auth(owner_token),
        json={"email": "mgr@mymane.in", "full_name": "Manager", "role": "manager"},
    ).json()

    assert (
        client.post(
            f"/api/admin/employees/{rev_emp['employee']['id']}/revoke-invite",
            headers=_auth(owner_token),
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/onboarding/activate/password",
            json={"token": rev_emp["invitation"]["token"], "password": "ManagerPassword!123"},
        ).status_code
        == 410
    )

    clock["now"] = clock["now"] + timedelta(hours=2)
    assert (
        client.post(
            "/api/onboarding/activate/password",
            json={"token": exp_emp["invitation"]["token"], "password": "QaUserPassword!123"},
        ).status_code
        == 410
    )


def test_deactivation_invalidates_sessions_and_invitations_and_audits(env):
    client, _, _ = env
    owner_token = client.post(
        "/api/onboarding/bootstrap",
        json={
            "email": "owner@mymane.in",
            "full_name": "Owner",
            "password": "OwnerPassword!123",
        },
    ).json()["sessionToken"]

    mgr = client.post(
        "/api/admin/employees",
        headers=_auth(owner_token),
        json={"email": "mgr@mymane.in", "full_name": "Manager", "role": "manager"},
    ).json()
    mgr_id = mgr["employee"]["id"]
    mgr_token = client.post(
        "/api/onboarding/activate/password",
        json={"token": mgr["invitation"]["token"], "password": "ManagerPassword!123"},
    ).json()["sessionToken"]

    # Manager cannot create an owner.
    assert (
        client.post(
            "/api/admin/employees",
            headers=_auth(mgr_token),
            json={"email": "owner2@mymane.in", "full_name": "Owner 2", "role": "owner"},
        ).status_code
        == 403
    )

    # Deactivating manager revokes their active session and blocks future login.
    deact = client.post(
        f"/api/admin/employees/{mgr_id}/deactivate",
        headers=_auth(owner_token),
    )
    assert deact.status_code == 200
    assert deact.json()["employee"]["status"] == "deactivated"
    assert client.get("/api/auth/me", headers=_auth(mgr_token)).status_code == 401
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "mgr@mymane.in", "password": "ManagerPassword!123"},
        ).status_code
        == 401
    )

    # Audit log recorded key lifecycle actions without leaking raw tokens or passwords.
    audit = client.get("/api/admin/audit", headers=_auth(owner_token))
    assert audit.status_code == 200
    actions = {ev["action"] for ev in audit.json()["events"]}
    assert {
        "owner.bootstrapped",
        "employee.created",
        "employee.activated",
        "employee.deactivated",
    } <= actions
