"""Verify PostgreSQL 16 backup, deletion, and full restore integrity for M2 pre-traffic readiness.

Usage:
    DATABASE_URL=postgresql+psycopg://mymane:mymane_local_dev@127.0.0.1:5432/mymane_voice \
        python scripts/db_backup_restore_check.py
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from packages.database import (  # noqa: E402
    CallRecord,
    CustomerProfile,
    Employee,
    Property,
    PropertyLead,
    RecordingAsset,
    StaffTask,
    create_session_factory,
    get_engine,
)

PG_USER = os.getenv("POSTGRES_USER", "mymane")
PG_DB = os.getenv("POSTGRES_DB", "mymane_voice")


def _run_docker_postgres(cmd: list[str], *, input_bytes: bytes | None = None) -> bytes:
    proc = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", *cmd],
        cwd=ROOT,
        input=input_bytes,
        capture_output=True,
        check=True,
    )
    return proc.stdout


def main() -> None:
    url = os.getenv("DATABASE_URL")
    if not url or not url.startswith("postgresql"):
        raise SystemExit("Set DATABASE_URL to your local PostgreSQL 16 instance before running.")

    engine = get_engine(url)
    session_factory = create_session_factory(engine)
    now = datetime.now(UTC)
    tag = f"bkp-{int(now.timestamp())}"

    # 1. Seed synthetic rows across core M2 tables.
    with session_factory() as db:
        emp = Employee(
            email=f"{tag}@mymane.in",
            full_name="Backup Check Staff",
            role="sales",
            status="active",
        )
        prop = Property(
            reference=f"BKP-{tag}",
            transaction="rent",
            property_type="apartment",
            locality="Tilakwadi",
            locality_normalized="tilakwadi",
            price_inr=16000,
            bedrooms=2,
            status="active",
        )
        cust = CustomerProfile(
            phone_hash=hashlib.sha256(f"98450{tag}".encode()).hexdigest(),
            phone_last4="9988",
            display_name="Backup Test Caller",
            preferred_language="kn",
            preferences_json=json.dumps({"locality": "Tilakwadi", "max_rent": 18000}),
        )
        db.add_all([emp, prop, cust])
        db.flush()

        lead = PropertyLead(
            intent="rent",
            property_type="apartment",
            locality="Tilakwadi",
            amount_inr=16000,
            bedrooms=2,
            source_room=tag,
            customer_id=cust.id,
            assigned_employee_id=emp.id,
        )
        db.add(lead)
        db.flush()

        task = StaffTask(
            idempotency_key=f"{tag}:handover",
            kind="handover",
            status="open",
            customer_id=cust.id,
            lead_id=lead.id,
            assigned_employee_id=emp.id,
            source_room=tag,
            summary="Backup verification handover",
        )
        db.add(task)
        db.flush()

        call = CallRecord(
            room_name=tag,
            direction="browser_trial",
            primary_language="kn",
            started_at=now - timedelta(seconds=65),
            ended_at=now,
            duration_seconds=65,
            turns_json=json.dumps([{"speaker": "caller", "language": "kn", "text": "test"}]),
            english_summary="Backup verification call.",
            matched_property_ids_json=json.dumps([prop.reference]),
            transfer_outcome="transferred",
            usage_json=json.dumps({"stt_seconds": 30, "tts_chars": 120}),
            estimated_cost_inr=0.95,
            customer_id=cust.id,
            lead_id=lead.id,
            task_id=task.id,
            handled_by_employee_id=emp.id,
        )
        db.add(call)
        db.flush()

        rec = RecordingAsset(
            call_id=call.id,
            storage_key=f"private/recordings/{tag}.ogg",
            duration_seconds=65,
            size_bytes=128000,
            expires_at=now + timedelta(days=90),
        )
        db.add(rec)
        db.commit()
        seeded_ids = {
            "employee": emp.id,
            "property": prop.id,
            "customer": cust.id,
            "lead": lead.id,
            "task": task.id,
            "call": call.id,
            "recording": rec.id,
        }

    def _counts() -> dict[str, int]:
        with session_factory() as db:
            return {
                "employees": db.scalar(select(func.count()).select_from(Employee)) or 0,
                "properties": db.scalar(select(func.count()).select_from(Property)) or 0,
                "customers": db.scalar(select(func.count()).select_from(CustomerProfile)) or 0,
                "leads": db.scalar(select(func.count()).select_from(PropertyLead)) or 0,
                "tasks": db.scalar(select(func.count()).select_from(StaffTask)) or 0,
                "calls": db.scalar(select(func.count()).select_from(CallRecord)) or 0,
                "recordings": db.scalar(select(func.count()).select_from(RecordingAsset)) or 0,
            }

    before_counts = _counts()

    with tempfile.TemporaryDirectory(prefix="mymane-pg-bkp-") as tmpdir:
        dump_path = Path(tmpdir) / "backup.sql"
        # 2. Take logical backup via pg_dump.
        dump_bytes = _run_docker_postgres(
            ["pg_dump", "-U", PG_USER, "-d", PG_DB, "--clean", "--if-exists"]
        )
        dump_path.write_bytes(dump_bytes)
        assert dump_path.stat().st_size > 1024, "Backup dump unexpectedly small."

        # 3. Exercise deletion (soft-delete customer + wipe all tables via schema reset).
        with session_factory() as db:
            c = db.get(CustomerProfile, seeded_ids["customer"])
            assert c is not None
            c.deleted_at = datetime.now(UTC)
            c.preferences_json = "{}"
            db.commit()
            assert db.get(CustomerProfile, seeded_ids["customer"]).preferences_json == "{}"  # type: ignore[union-attr]

        engine.dispose()
        _run_docker_postgres(
            [
                "psql",
                "-U",
                PG_USER,
                "-d",
                PG_DB,
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                "DROP SCHEMA public CASCADE; CREATE SCHEMA public;",
            ]
        )

        # 4. Restore from dump and verify row-for-row recovery.
        _run_docker_postgres(
            ["psql", "-U", PG_USER, "-d", PG_DB, "-v", "ON_ERROR_STOP=1"],
            input_bytes=dump_path.read_bytes(),
        )

    after_counts = _counts()
    assert after_counts == before_counts, (
        f"Mismatch after restore: {before_counts} != {after_counts}"
    )

    with session_factory() as db:
        restored_call = db.get(CallRecord, seeded_ids["call"])
        restored_cust = db.get(CustomerProfile, seeded_ids["customer"])
        assert restored_call is not None and restored_call.room_name == tag
        assert restored_cust is not None and restored_cust.deleted_at is None
        assert "Tilakwadi" in restored_cust.preferences_json

    print(
        json.dumps(
            {
                "status": "passed",
                "dumpBytes": len(dump_bytes),
                "verifiedCounts": after_counts,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
