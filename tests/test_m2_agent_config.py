"""Acceptance tests for M2 Deliverable 3: PostgreSQL AI config, rollback, leads, and DB-backed agent."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from apps.agent import main as agent_main
from apps.agent.pg_inventory import PostgresInventory
from apps.agent.trial import TrialActions
from apps.api.main import app
from apps.api.onboarding import get_db, get_now
from packages.database.models import Base


@pytest.fixture()
def env(tmp_path: Path):
    db_file = tmp_path / "m2_cfg.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    now = datetime(2026, 12, 23, 16, 0, tzinfo=UTC)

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


def test_ai_config_publish_rollback_and_live_agent_greeting(env, monkeypatch: pytest.MonkeyPatch):
    client, session_factory, owner_tok, sales_tok = env
    # Before publishing, default profile is returned.
    initial = client.get("/api/agent-config", headers=_auth(sales_tok)).json()
    assert initial["active"]["source"] == "default_profile"
    assert initial["revisions"] == []

    # Sales cannot publish config.
    payload = {
        "greeting": "ನಮಸ್ಕಾರ, ಮೈ ಮನೆ ಕಚೇರಿಯಿಂದ ಧ್ವನಿ ಮಾತಾಡ್ತಿದ್ದೀನಿ.",
        "fallback_language": "kn",
        "office_volume": 0.15,
        "voice_model": "bulbul:v4-flash",
        "voice_speaker": "chaitra_kn_conversation",
        "voice_pace": 1.05,
        "kannada_style": "Warm Belagavi Kannada.",
        "personality": "Warm local receptionist.",
        "rules": "Focus on Belagavi.",
    }
    assert (
        client.put("/api/agent-config", headers=_auth(sales_tok), json=payload).status_code == 403
    )

    # Owner publishes v1 and v2.
    v1 = client.put("/api/agent-config", headers=_auth(owner_tok), json=payload).json()["active"]
    assert v1["version"] == 1
    v2_payload = {**payload, "greeting": "ಹಲೋ, ಬೆಳಗಾವಿ ಮೈ ಮನೆ ಟೀಮ್ ಇಂದ ಧ್ವನಿ!"}
    v2 = client.put("/api/agent-config", headers=_auth(owner_tok), json=v2_payload).json()["active"]
    assert v2["version"] == 2

    # Agent session reads active v2 greeting directly from PostgreSQL without restart.
    repo = PostgresInventory(session_factory)
    monkeypatch.setenv("MYMANE_VOICE_ISOLATOR_MODE", "off")
    monkeypatch.setattr(agent_main, "_runtime_from_db", lambda: (repo, repo.load_active_config()))
    session = SimpleNamespace(
        on=lambda event: lambda fn: fn,
        start=AsyncMock(),
        say=AsyncMock(),
    )
    monkeypatch.setattr(agent_main, "make_session", lambda v: session)
    monkeypatch.setattr(agent_main.sarvam, "TTS", Mock())
    monkeypatch.setattr(
        agent_main,
        "BackgroundAudioPlayer",
        Mock(return_value=Mock(start=AsyncMock(), aclose=AsyncMock())),
    )
    ctx = SimpleNamespace(
        add_shutdown_callback=Mock(),
        connect=AsyncMock(),
        room=SimpleNamespace(
            name="room-m2", local_participant=SimpleNamespace(publish_data=AsyncMock())
        ),
        wait_for_participant=AsyncMock(),
    )
    asyncio.run(agent_main.entry(ctx))
    session.say.assert_awaited_once_with("ಹಲೋ, ಬೆಳಗಾವಿ ಮೈ ಮನೆ ಟೀಮ್ ಇಂದ ಧ್ವನಿ!")

    # Rollback to v1 restores v1 as active.
    rolled = client.post(f"/api/agent-config/{v1['id']}/rollback", headers=_auth(owner_tok)).json()[
        "active"
    ]
    assert rolled["version"] == 1
    assert repo.load_active_config().greeting == payload["greeting"]


def test_lead_persistence_and_knowledge_citation_tool(env):
    client, session_factory, owner_tok, sales_tok = env
    client.post(
        "/api/knowledge",
        headers=_auth(owner_tok),
        json={
            "title": "Visit scheduling policy",
            "category": "policy",
            "content": "Visits require staff confirmation against live slot availability.",
        },
    )
    repo = PostgresInventory(session_factory)
    actions = TrialActions(
        repository=repo,
        lead_sink=lambda lead: repo.save_lead(lead, source_room="trial-pg-1"),
        knowledge_lookup=repo.search_knowledge,
    )

    asyncio.run(
        actions.seller_intake(
            7000000, property_type="house", locality="Tilakwadi", raw_expression="70 lakh"
        )
    )
    policy_text = asyncio.run(actions.search_knowledge("visit scheduling"))
    assert "Visit scheduling policy" in policy_text
    assert actions.citations and actions.citations[0].startswith("knowledge:")

    leads = client.get("/api/leads", headers=_auth(sales_tok)).json()["leads"]
    assert len(leads) == 1
    assert leads[0]["intent"] == "sell"
    assert leads[0]["amountInr"] == 7000000
    assert leads[0]["rawExpression"] == "70 lakh"
    assert leads[0]["sourceRoom"] == "trial-pg-1"
