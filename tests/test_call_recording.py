"""Tests for live call WAV recording and authenticated recording stream endpoint."""

from __future__ import annotations

import wave
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from apps.agent.recorder import SAMPLE_RATE, CallAudioRecorder
from apps.api.main import app
from apps.api.onboarding import get_db, get_now
from packages.database.models import Base


@dataclass
class _FakeFrame:
    data: bytes
    sample_rate: int
    num_channels: int = 1


class _FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_call_audio_recorder_mixes_caller_and_resampled_agent_to_wav(tmp_path: Path):
    clock = _FakeClock()
    rec = CallAudioRecorder(clock=clock)

    # 0.5 s of caller audio at 16 kHz mono (constant +1000)
    caller_pcm = np.full(SAMPLE_RATE // 2, 1000, dtype=np.int16)
    rec.record_caller_frame(_FakeFrame(caller_pcm.tobytes(), sample_rate=16000, num_channels=1))

    # 0.5 s of agent audio at 24 kHz stereo (constant +2000) starting at t=0.25s
    clock.now = 0.25
    agent_stereo = np.full((12000, 2), 2000, dtype=np.int16)
    rec.record_agent_frame(_FakeFrame(agent_stereo.tobytes(), sample_rate=24000, num_channels=2))

    result = rec.save(tmp_path, "trial/room 42")
    assert result is not None
    assert result.content_type == "audio/wav"
    assert result.storage_key == "trial_room_42.wav"
    assert result.duration_seconds == 1

    wav_path = tmp_path / result.storage_key
    assert wav_path.is_file()
    assert result.size_bytes == wav_path.stat().st_size

    with wave.open(str(wav_path), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() == SAMPLE_RATE
        samples = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)

    # Expected length ~0.75s (12000 samples); overlap window [4000:8000] sums to ~3000.
    assert samples.size == 12000
    assert int(samples[1000]) == 1000
    assert abs(int(samples[5000]) - 3000) <= 5
    assert abs(int(samples[10000]) - 2000) <= 5


def test_call_audio_recorder_truncates_unplayed_agent_audio_on_barge_in(tmp_path: Path):
    clock = _FakeClock()
    rec = CallAudioRecorder(clock=clock)

    # Agent TTS buffers 2.0s of audio in a burst at t=0.0s
    agent_pcm = np.full(SAMPLE_RATE * 2, 2000, dtype=np.int16)
    rec.record_agent_frame(_FakeFrame(agent_pcm.tobytes(), sample_rate=16000, num_channels=1))

    # Caller interrupts at t=0.5s -> unplayed tail [0.5s..2.0s] must be dropped
    clock.now = 0.5
    rec.truncate_agent_at_now()

    res = rec.save(tmp_path, "trial-barge-in")
    assert res is not None
    with wave.open(str(tmp_path / res.storage_key), "rb") as wf:
        samples = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    assert samples.size == SAMPLE_RATE // 2


def test_recording_playback_grant_and_stream_endpoint(tmp_path: Path, monkeypatch):
    rec_dir = tmp_path / "recordings"
    rec_dir.mkdir()
    monkeypatch.setenv("MYMANE_RECORDINGS_DIR", str(rec_dir))

    # Create a tiny valid WAV file on disk.
    wav_path = rec_dir / "trial-stream-1.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(np.zeros(SAMPLE_RATE // 10, dtype=np.int16).tobytes())

    engine = create_engine(
        f"sqlite:///{(tmp_path / 'calls_stream.db').as_posix()}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sf = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    clock_box = [datetime(2026, 12, 27, 10, 0, tzinfo=UTC)]

    def _db():
        db = sf()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_now] = lambda: clock_box[0]
    try:
        client = TestClient(app, base_url="http://127.0.0.1:8000")

        # Bootstrap owner + sign in.
        r = client.post(
            "/api/onboarding/bootstrap",
            json={
                "full_name": "Asha Rao",
                "email": "asha@mymane.in",
                "password": "StrongPassword123!",
            },
        )
        assert r.status_code == 201
        token = r.json()["sessionToken"]
        headers = {"Authorization": f"Bearer {token}"}

        # Create call with recording pointing to wav_path.name.
        r = client.post(
            "/api/calls",
            headers=headers,
            json={
                "room_name": "trial-stream-1",
                "direction": "browser_trial",
                "primary_language": "kn",
                "duration_seconds": 12,
                "recording": {
                    "storage_key": wav_path.name,
                    "content_type": "audio/wav",
                    "duration_seconds": 12,
                    "size_bytes": wav_path.stat().st_size,
                },
            },
        )
        assert r.status_code == 201
        call_id = r.json()["call"]["id"]

        # Invalid grant is rejected.
        bad = client.get(f"/api/calls/{call_id}/recording/stream?grant=invalidtokenvalue")
        assert bad.status_code == 403

        # Authorize playback -> get streamUrl -> stream WAV bytes.
        grant_res = client.post(f"/api/calls/{call_id}/recording/playback", headers=headers)
        assert grant_res.status_code == 200
        body = grant_res.json()
        assert body["streamUrl"].startswith(f"/api/calls/{call_id}/recording/stream?grant=")

        stream_res = client.get(body["streamUrl"])
        assert stream_res.status_code == 200
        assert stream_res.headers["content-type"].startswith("audio/wav")
        assert stream_res.headers["cache-control"] == "no-store"
        assert stream_res.content[:4] == b"RIFF"

        # After 91 days, sign in again and run expiry sweep to purge DB + file on disk.
        clock_box[0] = clock_box[0] + timedelta(days=91)
        login_res = client.post(
            "/api/auth/login",
            json={"email": "asha@mymane.in", "password": "StrongPassword123!"},
        )
        assert login_res.status_code == 200
        fresh_headers = {"Authorization": f"Bearer {login_res.json()['sessionToken']}"}
        exp_res = client.post("/api/recordings/expire", headers=fresh_headers)
        assert exp_res.status_code == 200
        assert exp_res.json()["purgedCount"] == 1
        assert not wav_path.exists()
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
