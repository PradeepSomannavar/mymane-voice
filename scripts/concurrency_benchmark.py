"""Pre-traffic concurrency, isolation, voice-isolator latency, and cost benchmark.

Exercises 5 then 10 concurrent calls for:
  1. Scicom voice-isolator ('voicebot' INT8 ONNX) 50 ms frame processing latency & CPU headroom.
  2. Dedicated PostgreSQL 16 (or SQLite fallback) concurrent read/write room isolation.
  3. Per-call and monthly INR usage cost projections.

Usage:
    DATABASE_URL=postgresql+psycopg://mymane:mymane_local_dev@127.0.0.1:5432/mymane_voice \
        python scripts/concurrency_benchmark.py
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
from livekit import rtc
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from apps import config  # noqa: E402
from apps.agent.inventory import LeadRecord  # noqa: E402
from apps.agent.isolator import create_isolator  # noqa: E402
from apps.agent.pg_inventory import PostgresInventory, estimate_usage_cost_inr  # noqa: E402
from packages.database import (  # noqa: E402
    Base,
    CallRecord,
    Property,
    StaffTask,
    create_session_factory,
    get_engine,
)


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((pct / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 2)


def run_db_concurrency_test(
    session_factory: Any,
    concurrency: int,
    *,
    prefix: str = "bench",
) -> dict[str, Any]:
    """Run N concurrent rooms doing listing search, lead save, task save, and call persistence."""
    repo = PostgresInventory(session_factory)
    seed_ref = f"{prefix.upper()}-R{concurrency}"

    with session_factory() as db:
        if db.scalar(select(Property).where(Property.reference == seed_ref)) is None:
            db.add(
                Property(
                    reference=seed_ref,
                    transaction="rent",
                    property_type="apartment",
                    locality="Tilakwadi",
                    locality_normalized="tilakwadi",
                    price_inr=16500,
                    bedrooms=2,
                    status="active",
                )
            )
            db.commit()

    def _simulate_room(idx: int) -> tuple[str, float]:
        room = f"{prefix}-{concurrency}c-room-{idx:02d}"
        t0 = time.perf_counter()
        matches = repo.search_rentals("Tilakwadi", 2, 18000)
        assert any(m.reference == seed_ref for m in matches)
        lead_id = repo.save_lead(
            LeadRecord(
                intent="rent",
                property_type="apartment",
                locality=f"Ward-{idx}",
                amount_inr=15000 + idx * 250,
                raw_expression=f"{15000 + idx * 250}",
                bedrooms=2,
            ),
            source_room=room,
        )
        task_id, assignee_id = repo.save_staff_task(
            "handover",
            source_room=room,
            lead_id=lead_id,
            summary=f"Handover for {room}",
        )
        started = datetime.now(UTC) - timedelta(seconds=60 + idx)
        call_id = repo.save_call_record(
            room_name=room,
            primary_language="kn",
            started_at=started,
            ended_at=datetime.now(UTC),
            turns=[
                {
                    "speaker": "caller",
                    "language": "kn",
                    "text": f"Room {idx} query",
                    "timestamp_sec": 1.2,
                }
            ],
            matched_property_ids=[seed_ref],
            transfer_outcome="transferred",
            usage_counts={"audio": 35.0, "characters": 180, "input": 1200, "output": 160},
            lead_id=lead_id,
            task_id=task_id,
            handled_by_employee_id=assignee_id,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return call_id, elapsed_ms

    wall_t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(pool.map(_simulate_room, range(concurrency)))
    wall_ms = round((time.perf_counter() - wall_t0) * 1000.0, 2)

    call_ids = [cid for cid, _ in results]
    latencies = [ms for _, ms in results]
    assert len(set(call_ids)) == concurrency

    # Verify strict room isolation across all persisted rows.
    with session_factory() as db:
        for idx, cid in enumerate(call_ids):
            row = db.get(CallRecord, cid)
            assert row is not None
            expected_room = f"{prefix}-{concurrency}c-room-{idx:02d}"
            assert row.room_name == expected_room
            turns = json.loads(row.turns_json)
            assert turns[0]["text"] == f"Room {idx} query"
            task = db.get(StaffTask, row.task_id) if row.task_id else None
            assert task is not None and task.source_room == expected_room

    return {
        "concurrency": concurrency,
        "isolated": True,
        "wallMs": wall_ms,
        "perCallLatencyMs": {
            "p50": _percentile(latencies, 50),
            "p95": _percentile(latencies, 95),
            "max": round(max(latencies), 2),
        },
    }


def run_isolator_concurrency_benchmark(
    concurrency: int,
    *,
    frames_per_call: int = 20,
) -> dict[str, Any]:
    """Benchmark N concurrent Scicom voice-isolator ('voicebot') streams on 50 ms 16 kHz frames."""
    model_dir = config.voice_isolator_dir()
    if not config.voice_isolator_ready(model_dir=model_dir, mode="voicebot"):
        return {
            "concurrency": concurrency,
            "skipped": True,
            "reason": "Voice isolator model files not present locally.",
        }

    # Generate 50 ms synthetic speech-like tone frame (800 samples at 16 kHz).
    t = np.linspace(0, 0.05, 800, endpoint=False)
    pcm = (np.sin(2 * np.pi * 220 * t) * 8000).astype(np.int16).tobytes()

    isolators = [create_isolator("voicebot", model_dir) for _ in range(concurrency)]
    for iso in isolators:
        assert iso is not None
        iso.prepare()

    def _run_stream(iso: Any) -> list[float]:
        latencies: list[float] = []
        for _ in range(frames_per_call):
            frame = rtc.AudioFrame(
                data=pcm,
                sample_rate=16000,
                num_channels=1,
                samples_per_channel=800,
            )
            t0 = time.perf_counter()
            out = iso._process(frame)
            latencies.append((time.perf_counter() - t0) * 1000.0)
            assert out.samples_per_channel == 800
        return latencies

    try:
        wall_t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            nested = list(pool.map(_run_stream, isolators))
        wall_ms = round((time.perf_counter() - wall_t0) * 1000.0, 2)
    finally:
        for iso in isolators:
            if iso is not None:
                iso._close()

    all_lat = [x for sub in nested for x in sub]
    audio_stream_ms = frames_per_call * 50.0
    return {
        "concurrency": concurrency,
        "framesPerCall": frames_per_call,
        "frameBudgetMs": 50.0,
        "wallMs": wall_ms,
        "realtimeFactor": round(wall_ms / audio_stream_ms, 3),
        "frameLatencyMs": {
            "mean": round(statistics.mean(all_lat), 2),
            "p50": _percentile(all_lat, 50),
            "p95": _percentile(all_lat, 95),
            "p99": _percentile(all_lat, 99),
        },
        "withinRealtimeBudget": wall_ms <= audio_stream_ms,
    }


def project_costs_inr() -> dict[str, Any]:
    """Estimate per-call and monthly INR usage costs (excluding Plivo PSTN charges)."""
    profiles = {
        "short_1m": (60, {"audio": 30.0, "characters": 220, "input": 1200, "output": 160}),
        "typical_3m": (180, {"audio": 95.0, "characters": 650, "input": 3800, "output": 520}),
        "long_5m": (300, {"audio": 160.0, "characters": 1100, "input": 6400, "output": 850}),
    }
    per_call = {
        name: estimate_usage_cost_inr(dur, usage) for name, (dur, usage) in profiles.items()
    }
    typical = per_call["typical_3m"]
    return {
        "currency": "INR",
        "excludesPstn": True,
        "perCall": per_call,
        "monthlyTypical3m": {
            "100_calls": round(typical * 100, 2),
            "500_calls": round(typical * 500, 2),
            "1000_calls": round(typical * 1000, 2),
        },
    }


def main() -> None:
    url = os.getenv("DATABASE_URL")
    temp_ctx = None
    if url:
        engine = get_engine(url)
        backend = "postgresql"
    else:
        temp_ctx = tempfile.TemporaryDirectory(prefix="mymane-bench-")
        db_file = Path(temp_ctx.name) / "bench.db"
        engine = get_engine(f"sqlite:///{db_file.as_posix()}")
        Base.metadata.create_all(engine)
        backend = "sqlite"

    session_factory = create_session_factory(engine)
    tag = f"b{int(time.time())}"
    try:
        report = {
            "backend": backend,
            "dbConcurrency": [
                run_db_concurrency_test(session_factory, 5, prefix=tag),
                run_db_concurrency_test(session_factory, 10, prefix=tag),
            ],
            "voiceIsolatorConcurrency": [
                run_isolator_concurrency_benchmark(5),
                run_isolator_concurrency_benchmark(10),
            ],
            "costProjections": project_costs_inr(),
        }
        print(json.dumps(report, indent=2))
    finally:
        engine.dispose()
        if temp_ctx is not None:
            temp_ctx.cleanup()


if __name__ == "__main__":
    main()
