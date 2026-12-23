"""Acceptance tests for M2 Deliverable 2: property editor, CSV/Excel import, and knowledge base."""

from __future__ import annotations

import asyncio
import io
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from apps.agent.pg_inventory import PostgresInventory
from apps.agent.trial import TrialActions
from apps.api.main import app
from apps.api.onboarding import get_db, get_now
from packages.database.models import Base


@pytest.fixture()
def env(tmp_path: Path):
    db_file = tmp_path / "m2_props.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    now = datetime(2026, 12, 23, 15, 0, tzinfo=UTC)

    def _db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_now] = lambda: now

    client = TestClient(app, base_url="http://127.0.0.1:8000")
    owner_tok = client.post(
        "/api/onboarding/bootstrap",
        json={"email": "owner@mymane.in", "full_name": "Owner", "password": "OwnerPassword!123"},
    ).json()["sessionToken"]
    sales_inv = client.post(
        "/api/admin/employees",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"email": "sales@mymane.in", "full_name": "Sales", "role": "sales"},
    ).json()["invitation"]["token"]
    sales_tok = client.post(
        "/api/onboarding/activate/password",
        json={"token": sales_inv, "password": "SalesPassword!123"},
    ).json()["sessionToken"]
    try:
        yield client, session_factory, owner_tok, sales_tok
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _auth(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


def test_csv_import_reports_invalid_avoids_duplicates_and_excludes_withdrawn(env):
    client, session_factory, owner_tok, sales_tok = env
    csv_body = (
        "reference,transaction,property_type,locality,bedrooms,price_inr,status,parking,lift,deposit_inr\n"
        "R1,rent,flat,Tilakwadi,2,17500,active,car,yes,50000\n"
        "R2,rent,flat,Tilakwadi,2,15000,withdrawn,,,\n"
        "R1,rent,flat,Tilakwadi,2,17500,active,,,\n"
        "BAD1,rent,flat,Tilakwadi,2,-500,active,,,\n"
        "BAD2,unknown,flat,Tilakwadi,2,18000,active,,,\n"
    )
    # Sales cannot import.
    assert (
        client.post(
            "/api/properties/import",
            headers=_auth(sales_tok),
            files={"file": ("listings.csv", csv_body.encode("utf-8"), "text/csv")},
        ).status_code
        == 403
    )

    res = client.post(
        "/api/properties/import",
        headers=_auth(owner_tok),
        files={"file": ("listings.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["imported"] == ["R1", "R2"]
    assert body["importedCount"] == 2
    assert len(body["skippedDuplicates"]) == 1
    assert body["skippedDuplicates"][0]["reference"] == "R1"
    assert len(body["invalidRows"]) == 2
    assert {r["reference"] for r in body["invalidRows"]} == {"BAD1", "BAD2"}

    # Re-importing the same CSV skips both R1 and R2 as duplicates.
    again = client.post(
        "/api/properties/import",
        headers=_auth(owner_tok),
        files={"file": ("listings.csv", csv_body.encode("utf-8"), "text/csv")},
    ).json()
    assert again["importedCount"] == 0
    assert len(again["skippedDuplicates"]) == 3

    # Active search excludes withdrawn R2 and cites R1 internally.
    active = client.get(
        "/api/properties?transaction=rent&locality=ಟಿಳಕವಾಡಿ&max_price_inr=18000",
        headers=_auth(sales_tok),
    ).json()["properties"]
    assert [p["reference"] for p in active] == ["R1"]
    assert active[0]["citation"]["kind"] == "listing"
    assert active[0]["citation"]["reference"] == "R1"

    # Agent PostgresInventory also excludes withdrawn R2 and matches R1.
    repo = PostgresInventory(session_factory)
    actions = TrialActions(repository=repo)
    reply_ok = asyncio.run(actions.rentals("Tilakwadi", 2, 18000))
    reply_low = asyncio.run(actions.rentals("Tilakwadi", 2, 16000))
    assert "R1" in reply_ok and "R2" not in reply_ok
    assert reply_low.startswith("No active match")


def test_excel_xlsx_import_and_property_withdrawal(env):
    client, _, owner_tok, _ = env
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["reference", "transaction", "property_type", "locality", "price_inr", "dimensions"])
    ws.append(["S1", "buy", "plot", "Angol", 4200000, "30x40"])
    ws.append(["BAD3", "buy", "plot", "", 1000000, "30x40"])
    buf = io.BytesIO()
    wb.save(buf)

    res = client.post(
        "/api/properties/import",
        headers=_auth(owner_tok),
        files={
            "file": (
                "sales.xlsx",
                buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res.status_code == 200
    assert res.json()["imported"] == ["S1"]
    assert len(res.json()["invalidRows"]) == 1

    # Withdraw S1 via editor PATCH and confirm it disappears from active listings.
    listed = client.get("/api/properties", headers=_auth(owner_tok)).json()["properties"]
    assert len(listed) == 1
    prop_id = listed[0]["id"]
    patched = client.patch(
        f"/api/properties/{prop_id}",
        headers=_auth(owner_tok),
        json={"status": "withdrawn"},
    )
    assert patched.status_code == 200
    assert patched.json()["property"]["status"] == "withdrawn"
    assert client.get("/api/properties", headers=_auth(owner_tok)).json()["properties"] == []


def test_knowledge_base_citations_and_postgres_lookup(env):
    client, session_factory, owner_tok, sales_tok = env
    created = client.post(
        "/api/knowledge",
        headers=_auth(owner_tok),
        json={
            "title": "Rental brokerage policy",
            "category": "policy",
            "content": "Standard rental brokerage in Belagavi is confirmed by staff before signing.",
        },
    )
    assert created.status_code == 201
    doc = created.json()["document"]
    assert doc["citation"]["kind"] == "knowledge"
    assert doc["citation"]["title"] == "Rental brokerage policy"

    found = client.get("/api/knowledge?q=brokerage", headers=_auth(sales_tok)).json()["documents"]
    assert len(found) == 1 and found[0]["id"] == doc["id"]

    repo = PostgresInventory(session_factory)
    cites = repo.search_knowledge("brokerage")
    assert len(cites) == 1
    assert cites[0].citation_id == f"knowledge:{doc['id']}:Rental brokerage policy"
