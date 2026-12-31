"""Acceptance tests for M2 Deliverable 5: call history, private playback RBAC, analysis, and 90-day expiry."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from apps.api.main import app
from apps.api.onboarding import get_db, get_now
from packages.database.models import AuditEvent, Base, PropertyLead, RecordingAsset


@pytest.fixture()
def env(tmp_path: Path):
    db_file = tmp_path / "m2_calls.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    clock = [datetime(2026, 12, 23, 18, 0, tzinfo=UTC)]

    def _db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_now] = lambda: clock[0]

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

    qa_created = client.post(
        "/api/admin/employees",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"email": "ravi@mymane.in", "full_name": "Ravi QA", "role": "qa"},
    ).json()
    qa_tok = client.post(
        "/api/onboarding/activate/password",
        json={"token": qa_created["invitation"]["token"], "password": "QaPassword!12345"},
    ).json()["sessionToken"]

    try:
        yield {
            "client": client,
            "session_factory": session_factory,
            "clock": clock,
            "owner_tok": owner_tok,
            "owner_id": owner_id,
            "sales_tok": sales_tok,
            "sales_id": sales_id,
            "qa_tok": qa_tok,
        }
    finally:
        app.dependency_overrides.clear()


def test_call_history_correlates_turns_summary_lead_task_cost_and_recording(env):
    client: TestClient = env["client"]
    owner_tok: str = env["owner_tok"]
    sales_id: str = env["sales_id"]
    session_factory = env["session_factory"]

    # Create customer, lead, and handover task to correlate in one call record.
    cust = client.post(
        "/api/customers",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "phone": "+91 98450 22334",
            "display_name": "Prashant Kulkarni",
            "preferred_language": "kn",
            "owner_employee_id": sales_id,
        },
    ).json()["customer"]

    with session_factory() as db:
        lead = PropertyLead(
            intent="rent",
            property_type="apartment",
            locality="Tilakwadi",
            amount_inr=16000,
            bedrooms=2,
            source_room="call-tilakwadi-01",
            customer_id=cust["id"],
            assigned_employee_id=sales_id,
        )
        db.add(lead)
        db.commit()
        lead_id = lead.id

    task = client.post(
        "/api/tasks",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "idempotency_key": "call-tilakwadi-01-handover",
            "kind": "handover",
            "customer_id": cust["id"],
            "lead_id": lead_id,
            "source_room": "call-tilakwadi-01",
            "summary": "Caller requested human handoff for R1 Tilakwadi 2BHK.",
        },
    ).json()["task"]

    created = client.post(
        "/api/calls",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "room_name": "call-tilakwadi-01",
            "direction": "inbound",
            "primary_language": "kn",
            "duration_seconds": 145,
            "turns": [
                {
                    "speaker": "caller",
                    "language": "kn",
                    "text": "ತಿಳಕವಾಡಿಯಲ್ಲಿ 18,000 ಒಳಗೆ 2 BHK ಬಾಡಿಗೆ ಮನೆ ಬೇಕು.",
                    "timestamp_sec": 2.4,
                },
                {
                    "speaker": "agent",
                    "language": "kn",
                    "text": "ತಿಳಕವಾಡಿಯಲ್ಲಿ 16,000 ರೂಪಾಯಿಗೆ 2 BHK ಫ್ಲಾಟ್ ಲಭ್ಯವಿದೆ.",
                    "timestamp_sec": 5.1,
                },
                {
                    "speaker": "caller",
                    "language": "en",
                    "text": "Great, can you connect me to your team for a visit?",
                    "timestamp_sec": 12.0,
                },
            ],
            "english_summary": (
                "Caller asked in Kannada for a 2BHK rental in Tilakwadi under INR 18,000, "
                "matched R1 at INR 16,000, switched to English, and was transferred to Asha Sales."
            ),
            "matched_property_ids": ["R1"],
            "transfer_outcome": "transferred",
            "usage": {
                "stt_seconds": 90.0,
                "tts_chars": 420,
                "llm_input_tokens": 1800,
                "llm_output_tokens": 240,
            },
            "customer_id": cust["id"],
            "lead_id": lead_id,
            "task_id": task["id"],
            "handled_by_employee_id": sales_id,
            "recording": {
                "storage_key": "private/recordings/2026/12/call-tilakwadi-01.ogg",
                "content_type": "audio/ogg",
                "duration_seconds": 145,
                "size_bytes": 512000,
            },
        },
    )
    assert created.status_code == 201
    call = created.json()["call"]
    call_id = call["id"]

    # Listing endpoint shows call summary, duration, transfer outcome, and estimated cost.
    listed = client.get("/api/calls", headers={"Authorization": f"Bearer {owner_tok}"})
    assert listed.status_code == 200
    assert len(listed.json()["calls"]) == 1
    assert listed.json()["calls"][0]["estimatedCostInr"] > 0

    # Detail endpoint correlates turns, English summary, listing, lead, handoff task, and recording.
    detail = client.get(f"/api/calls/{call_id}", headers={"Authorization": f"Bearer {owner_tok}"})
    assert detail.status_code == 200
    body = detail.json()["call"]
    assert len(body["turns"]) == 3
    assert body["turns"][0]["language"] == "kn"
    assert body["turns"][2]["language"] == "en"
    assert "Tilakwadi" in body["englishSummary"]
    assert body["matchedPropertyIds"] == ["R1"]
    assert body["durationSeconds"] == 145
    assert body["transferOutcome"] == "transferred"
    assert body["estimatedCostInr"] > 0
    assert body["lead"]["locality"] == "Tilakwadi"
    assert body["task"]["kind"] == "handover"
    assert body["handledBy"]["fullName"] == "Asha Sales"
    assert body["recording"]["playable"] is True
    assert "storageKey" not in body["recording"]
    assert "storage_key" not in body["recording"]


def test_recording_playback_rbac_and_90_day_simulated_clock_expiry(env):
    client: TestClient = env["client"]
    owner_tok: str = env["owner_tok"]
    sales_tok: str = env["sales_tok"]
    qa_tok: str = env["qa_tok"]
    clock: list[datetime] = env["clock"]
    session_factory = env["session_factory"]

    call = client.post(
        "/api/calls",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "room_name": "call-retention-01",
            "duration_seconds": 60,
            "english_summary": "Short rental inquiry with recording.",
            "recording": {
                "storage_key": "private/recordings/2026/12/call-retention-01.ogg",
                "duration_seconds": 60,
                "size_bytes": 210000,
            },
        },
    ).json()["call"]
    call_id = call["id"]
    rec_id = call["recording"]["id"]

    # Day 0: sales is denied playback (403); QA and Owner are authorized with no-store grant.
    sales_resp = client.post(
        f"/api/calls/{call_id}/recording/playback",
        headers={"Authorization": f"Bearer {sales_tok}"},
    )
    assert sales_resp.status_code == 403

    qa_resp = client.post(
        f"/api/calls/{call_id}/recording/playback",
        headers={"Authorization": f"Bearer {qa_tok}"},
    )
    assert qa_resp.status_code == 200
    assert qa_resp.headers["cache-control"] == "no-store"
    assert qa_resp.json()["authorized"] is True
    assert qa_resp.json()["grantToken"]

    # Advance simulated clock to Day 89 and sign in with a fresh session.
    clock[0] = clock[0] + timedelta(days=89)
    owner_tok = client.post(
        "/api/auth/login",
        json={"email": "owner@mymane.in", "password": "OwnerPassword!123"},
    ).json()["sessionToken"]
    sales_tok = client.post(
        "/api/auth/login",
        json={"email": "asha@mymane.in", "password": "SalesPassword!123"},
    ).json()["sessionToken"]

    sweep_89 = client.post(
        "/api/recordings/expire",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert sweep_89.status_code == 200
    assert sweep_89.json()["purgedCount"] == 0

    still_ok = client.post(
        f"/api/calls/{call_id}/recording/playback",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert still_ok.status_code == 200

    # Advance simulated clock past Day 90 (Day 90 + 1 second) and sign in with fresh sessions.
    clock[0] = clock[0] + timedelta(days=1, seconds=1)
    owner_tok = client.post(
        "/api/auth/login",
        json={"email": "owner@mymane.in", "password": "OwnerPassword!123"},
    ).json()["sessionToken"]
    sales_tok = client.post(
        "/api/auth/login",
        json={"email": "asha@mymane.in", "password": "SalesPassword!123"},
    ).json()["sessionToken"]

    # Playback is immediately rejected with 410 Gone even before the expiry sweep runs.
    expired_play = client.post(
        f"/api/calls/{call_id}/recording/playback",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert expired_play.status_code == 410

    # Sales cannot run the admin expiry sweep.
    sales_sweep = client.post(
        "/api/recordings/expire",
        headers={"Authorization": f"Bearer {sales_tok}"},
    )
    assert sales_sweep.status_code == 403

    # Admin runs expiry sweep: purges recording, clears storage_key, writes audit event.
    sweep_90 = client.post(
        "/api/recordings/expire",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert sweep_90.status_code == 200
    assert sweep_90.json()["purgedCount"] == 1
    assert sweep_90.json()["purgedRecordingIds"] == [rec_id]

    # Second sweep is idempotent.
    sweep_repeat = client.post(
        "/api/recordings/expire",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert sweep_repeat.json()["purgedCount"] == 0

    with session_factory() as db:
        rec = db.get(RecordingAsset, rec_id)
        assert rec is not None
        assert rec.deleted_at is not None
        assert rec.storage_key == ""
        audit = db.scalar(select(AuditEvent).where(AuditEvent.action == "recording.expired_purged"))
        assert audit is not None
        assert rec_id in audit.detail


def test_unavailable_listing_and_busy_employee_fallback_recorded(env):
    client: TestClient = env["client"]
    owner_tok: str = env["owner_tok"]

    task = client.post(
        "/api/tasks",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "idempotency_key": "call-busy-01-callback",
            "kind": "callback",
            "source_room": "call-busy-01",
            "summary": "No matching 4BHK villa in Shahapur; sales team busy; callback scheduled.",
        },
    ).json()["task"]

    res = client.post(
        "/api/calls",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "room_name": "call-busy-01",
            "primary_language": "kn",
            "duration_seconds": 78,
            "english_summary": "Requested unavailable 4BHK villa in Shahapur; employee busy; callback created.",
            "matched_property_ids": [],
            "transfer_outcome": "busy_fallback",
            "task_id": task["id"],
        },
    )
    assert res.status_code == 201
    filtered = client.get(
        "/api/calls?transfer_outcome=busy_fallback",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert filtered.status_code == 200
    assert len(filtered.json()["calls"]) == 1
    assert filtered.json()["calls"][0]["matchedPropertyIds"] == []
    assert filtered.json()["calls"][0]["taskId"] == task["id"]


def test_manual_recording_delete_preserves_call_and_transcript(env):
    client: TestClient = env["client"]
    owner_tok: str = env["owner_tok"]
    sales_tok: str = env["sales_tok"]

    created = client.post(
        "/api/calls",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={
            "room_name": "call-manual-del-01",
            "primary_language": "kn",
            "duration_seconds": 65,
            "english_summary": "Caller wants a 30x40 plot in Tilakwadi.",
            "turns": [
                {
                    "speaker": "caller",
                    "language": "kn",
                    "text": "30-40 plot ಬೇಕು",
                    "timestamp_sec": 1.0,
                }
            ],
            "recording": {
                "storage_key": "call-manual-del-01.wav",
                "content_type": "audio/wav",
                "duration_seconds": 65,
                "size_bytes": 2_097_152,
            },
        },
    )
    assert created.status_code == 201
    call_id = created.json()["call"]["id"]

    # Non-admin cannot delete recordings.
    denied = client.post(
        "/api/recordings/delete",
        headers={"Authorization": f"Bearer {sales_tok}"},
        json={"callIds": [call_id]},
    )
    assert denied.status_code == 403

    # Empty filter is rejected.
    bad = client.post(
        "/api/recordings/delete",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={},
    )
    assert bad.status_code == 400

    # Admin deletes the selected recording; call record and transcript remain intact.
    deleted = client.post(
        "/api/recordings/delete",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"callIds": [call_id]},
    )
    assert deleted.status_code == 200
    body = deleted.json()
    assert body["deletedCount"] == 1
    assert body["deletedCallIds"] == [call_id]
    assert body["freedBytes"] == 2_097_152

    detail = client.get(
        f"/api/calls/{call_id}",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert detail.status_code == 200
    call = detail.json()["call"]
    assert call["englishSummary"] == "Caller wants a 30x40 plot in Tilakwadi."
    assert len(call["turns"]) == 1
    assert call["recording"]["playable"] is False
    assert call["recording"]["deletedAt"] is not None
