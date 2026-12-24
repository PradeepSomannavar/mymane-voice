"""Tests for automatic live-call and staff-task persistence from Dhvani into PostgreSQL."""

from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from apps.agent.inventory import LeadRecord
from apps.agent.pg_inventory import PostgresInventory
from apps.agent.trial import TrialActions
from apps.api.main import app
from apps.api.onboarding import get_db
from packages.database.models import Base, CallRecord, Employee, Property, StaffTask


def _setup_db(tmp_path: Path):
    db_file = tmp_path / "auto_persist.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def test_trial_actions_tracks_matches_and_persists_idempotent_tasks_and_calls(tmp_path: Path):
    session_factory = _setup_db(tmp_path)
    repo = PostgresInventory(session_factory)

    def _db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    owner_tok = client.post(
        "/api/onboarding/bootstrap",
        json={
            "email": "owner@mymane.in",
            "full_name": "Owner",
            "password": "OwnerPassword!123",
        },
    ).json()["sessionToken"]

    with session_factory() as db:
        sales = Employee(
            email="asha@mymane.in",
            full_name="Asha Sales",
            role="sales",
            status="active",
        )
        prop = Property(
            reference="AUTO-R1",
            transaction="rent",
            property_type="apartment",
            locality="Tilakwadi",
            locality_normalized="tilakwadi",
            price_inr=16500,
            bedrooms=2,
            status="active",
        )
        db.add_all([sales, prop])
        db.commit()
        sales_id = sales.id

    room = "trial-auto-001"
    saved_leads: list[str] = []
    saved_tasks: list[tuple[str, str | None]] = []

    actions = TrialActions(
        repository=repo,
        lead_sink=lambda lead: saved_leads.append(repo.save_lead(lead, source_room=room)),
        task_sink=lambda kind: saved_tasks.append(
            repo.save_staff_task(
                kind,
                source_room=room,
                lead_id=saved_leads[-1] if saved_leads else None,
            )
        ),
    )

    result = asyncio.run(actions.rentals("Tilakwadi", 2, 18000))
    assert "AUTO-R1" in result
    assert actions.matched_references == ["AUTO-R1"]

    asyncio.run(actions.staff_request("handover"))
    # Repeating the same request in the same room creates no duplicate task.
    asyncio.run(actions.staff_request("handover"))
    assert len(saved_tasks) == 1
    task_id, assignee_id = saved_tasks[0]
    assert assignee_id == sales_id

    # Even direct duplicate call to save_staff_task is idempotent.
    task_id_dup, _ = repo.save_staff_task("handover", source_room=room)
    assert task_id_dup == task_id

    started = datetime(2026, 12, 24, 6, 0, tzinfo=UTC)
    ended = started + timedelta(seconds=92)
    call_id = repo.save_call_record(
        room_name=room,
        primary_language="kn",
        started_at=started,
        ended_at=ended,
        turns=[
            {
                "speaker": "caller",
                "language": "kn",
                "text": "ತಿಳಕವಾಡಿಯಲ್ಲಿ 2 BHK ಬಾಡಿಗೆ ಮನೆ ಬೇಕು.",
                "timestamp_sec": 2.1,
            },
            {
                "speaker": "agent",
                "language": "kn",
                "text": "ತಿಳಕವಾಡಿಯಲ್ಲಿ 16,500 ರೂಪಾಯಿಗೆ 2 BHK ಫ್ಲಾಟ್ ಲಭ್ಯವಿದೆ.",
                "timestamp_sec": 4.8,
            },
        ],
        matched_property_ids=actions.matched_references,
        transfer_outcome="transferred",
        usage_counts={"audio": 42.0, "characters": 180, "input": 1200, "output": 160},
        task_id=task_id,
        handled_by_employee_id=assignee_id,
    )
    # Idempotent by room_name.
    assert (
        repo.save_call_record(
            room_name=room,
            primary_language="kn",
            started_at=started,
            ended_at=ended,
            turns=[],
            matched_property_ids=[],
            transfer_outcome="none",
            usage_counts={},
        )
        == call_id
    )

    # Verify the auto-persisted call appears directly in the Call History API.
    try:
        detail = client.get(
            f"/api/calls/{call_id}", headers={"Authorization": f"Bearer {owner_tok}"}
        )
        assert detail.status_code == 200
        body = detail.json()["call"]
        assert body["roomName"] == room
        assert body["matchedPropertyIds"] == ["AUTO-R1"]
        assert body["transferOutcome"] == "transferred"
        assert body["durationSeconds"] == 92
        assert body["estimatedCostInr"] > 0
        assert body["task"]["id"] == task_id
        assert body["handledBy"]["fullName"] == "Asha Sales"
        assert len(body["turns"]) == 2
        assert "AUTO-R1" in body["englishSummary"]
    finally:
        app.dependency_overrides.clear()


def test_concurrent_calls_persist_with_strict_room_isolation(tmp_path: Path):
    session_factory = _setup_db(tmp_path)
    repo = PostgresInventory(session_factory)

    def _run_room(idx: int) -> str:
        room = f"concurrent-room-{idx:02d}"
        lead_id = repo.save_lead(
            LeadRecord(
                intent="buy",
                property_type="plot",
                locality=f"Sector {idx}",
                amount_inr=2_000_000 + idx * 100_000,
                raw_expression=f"{20 + idx} lakh",
            ),
            source_room=room,
        )
        task_id, assignee_id = repo.save_staff_task(
            "callback",
            source_room=room,
            lead_id=lead_id,
            summary=f"Callback for {room}",
        )
        started = datetime(2026, 12, 24, 6, 0, tzinfo=UTC)
        return repo.save_call_record(
            room_name=room,
            primary_language="kn",
            started_at=started,
            ended_at=started + timedelta(seconds=30 + idx),
            turns=[
                {"speaker": "caller", "language": "kn", "text": f"Query {idx}", "timestamp_sec": 1}
            ],
            matched_property_ids=[f"REF-{idx}"],
            transfer_outcome="callback_scheduled",
            usage_counts={"audio": 15.0, "characters": 90, "input": 500, "output": 80},
            lead_id=lead_id,
            task_id=task_id,
            handled_by_employee_id=assignee_id,
        )

    with ThreadPoolExecutor(max_workers=10) as pool:
        call_ids = list(pool.map(_run_room, range(10)))

    assert len(set(call_ids)) == 10
    with session_factory() as db:
        rows = db.scalars(select(CallRecord)).all()
        tasks = db.scalars(select(StaffTask)).all()
        assert len(rows) == 10
        assert len(tasks) == 10
        for row in rows:
            idx = int(row.room_name.rsplit("-", 1)[-1])
            turns = json.loads(row.turns_json)
            assert turns == [
                {"speaker": "caller", "language": "kn", "text": f"Query {idx}", "timestamp_sec": 1}
            ]
            assert json.loads(row.matched_property_ids_json) == [f"REF-{idx}"]
