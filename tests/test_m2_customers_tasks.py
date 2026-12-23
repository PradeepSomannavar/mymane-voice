"""Acceptance tests for M2 Deliverable 4: customer verification, lead ownership, and idempotent tasks."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from apps.api.main import app
from apps.api.onboarding import get_db, get_now
from packages.database.models import Base, PropertyLead


@pytest.fixture()
def env(tmp_path: Path):
    db_file = tmp_path / "m2_cust.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    now = datetime(2026, 12, 23, 17, 0, tzinfo=UTC)

    def _db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_now] = lambda: now

    client = TestClient(app, base_url="http://127.0.0.1:8000")
    owner = client.post(
        "/api/onboarding/bootstrap",
        json={"email": "owner@mymane.in", "full_name": "Owner", "password": "OwnerPassword!123"},
    ).json()
    owner_tok = owner["sessionToken"]
    owner_id = owner["employee"]["id"]

    sales_created = client.post(
        "/api/admin/employees",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"email": "asha@mymane.in", "full_name": "Asha Sales", "role": "sales"},
    ).json()
    sales_id = sales_created["employee"]["id"]
    sales_tok = client.post(
        "/api/onboarding/activate/password",
        json={"token": sales_created["invitation"]["token"], "password": "SalesPassword!123"},
    ).json()["sessionToken"]

    try:
        yield client, session_factory, owner_tok, owner_id, sales_tok, sales_id
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _auth(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


def test_shared_phone_recall_requires_verification_and_supports_deletion(env):
    client, _, owner_tok, _, sales_tok, sales_id = env
    created = client.post(
        "/api/customers",
        headers=_auth(owner_tok),
        json={
            "phone": "+91 98765 43210",
            "display_name": "Ramesh Kulkarni",
            "preferred_language": "kn",
            "preferences": {"locality": "Tilakwadi", "rejected": ["R2"]},
            "owner_employee_id": sales_id,
        },
    )
    assert created.status_code == 201
    cust = created.json()["customer"]
    assert cust["phoneMasked"] == "••••3210"

    # Unverified recall on shared phone reveals zero history.
    denied1 = client.post(
        "/api/customers/recall",
        headers=_auth(sales_tok),
        json={"phone": "919876543210", "verified": False},
    ).json()
    assert denied1 == {"verified": False, "found": True, "history": None}

    # Wrong caller name on shared phone also denied.
    denied2 = client.post(
        "/api/customers/recall",
        headers=_auth(sales_tok),
        json={"phone": "919876543210", "verified": True, "verification_name": "Someone Else"},
    ).json()
    assert denied2 == {"verified": False, "found": True, "history": None}

    # Verified caller recalls preferences cleanly.
    ok = client.post(
        "/api/customers/recall",
        headers=_auth(sales_tok),
        json={"phone": "919876543210", "verified": True, "verification_name": "Ramesh Kulkarni"},
    ).json()
    assert ok["verified"] is True
    assert ok["history"]["customer"]["preferences"]["locality"] == "Tilakwadi"

    # Correction and deletion clear preferences and hide profile.
    assert (
        client.patch(
            f"/api/customers/{cust['id']}",
            headers=_auth(sales_tok),
            json={"preferences": {"locality": "Shahapur"}},
        ).status_code
        == 200
    )
    assert (
        client.delete(f"/api/customers/{cust['id']}", headers=_auth(owner_tok)).status_code == 200
    )
    after_del = client.post(
        "/api/customers/recall",
        headers=_auth(sales_tok),
        json={"phone": "919876543210", "verified": True, "verification_name": "Ramesh Kulkarni"},
    ).json()
    assert after_del == {"verified": False, "found": False, "history": None}


def test_lead_ownership_and_idempotent_handover_routing(env):
    client, session_factory, owner_tok, owner_id, sales_tok, sales_id = env
    cust_id = client.post(
        "/api/customers",
        headers=_auth(owner_tok),
        json={
            "phone": "+91 90000 11111",
            "display_name": "Meera Joshi",
            "owner_employee_id": sales_id,
        },
    ).json()["customer"]["id"]

    with session_factory() as db:
        lead = PropertyLead(
            intent="rent",
            property_type="flat",
            locality="Tilakwadi",
            amount_inr=18000,
            customer_id=cust_id,
        )
        db.add(lead)
        db.commit()
        lead_id = lead.id

    # Assign lead to active sales rep.
    assigned = client.patch(
        f"/api/leads/{lead_id}/assign",
        headers=_auth(owner_tok),
        json={"employee_id": sales_id},
    )
    assert assigned.status_code == 200
    assert assigned.json()["assignedEmployeeId"] == sales_id

    # Repeated callback events with the same idempotency_key create exactly ONE task routed to owner.
    payload = {
        "idempotency_key": "room-abc:callback",
        "kind": "callback",
        "customer_id": cust_id,
        "lead_id": lead_id,
        "source_room": "room-abc",
        "summary": "Caller requested staff callback for Tilakwadi 2 BHK.",
    }
    first = client.post("/api/tasks", headers=_auth(sales_tok), json=payload).json()
    second = client.post("/api/tasks", headers=_auth(sales_tok), json=payload).json()
    third = client.post("/api/tasks", headers=_auth(sales_tok), json=payload).json()
    assert first["created"] is True
    assert second["created"] is False and third["created"] is False
    assert first["task"]["id"] == second["task"]["id"] == third["task"]["id"]
    assert first["task"]["assignedEmployeeId"] == sales_id

    # Deactivating the customer's sales owner falls back to active owner on next handover task.
    assert (
        client.post(
            f"/api/admin/employees/{sales_id}/deactivate", headers=_auth(owner_tok)
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/leads/{lead_id}/assign",
            headers=_auth(owner_tok),
            json={"employee_id": sales_id},
        ).status_code
        == 400
    )
    fallback_task = client.post(
        "/api/tasks",
        headers=_auth(owner_tok),
        json={
            "idempotency_key": "room-xyz:handover",
            "kind": "handover",
            "customer_id": cust_id,
            "source_room": "room-xyz",
            "summary": "Warm handover requested while sales owner is inactive.",
        },
    ).json()
    assert fallback_task["created"] is True
    assert fallback_task["task"]["assignedEmployeeId"] == owner_id
