"""Unit tests for the local Scicom voice isolator FrameProcessor."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import ClassVar

import numpy as np
import pytest
from livekit import rtc

from apps.agent.isolator import (
    SAMPLE_RATE,
    ScicomFrameProcessor,
    check_model_dir,
    create_isolator,
)


def _frame(samples: np.ndarray, *, rate: int = SAMPLE_RATE, channels: int = 1) -> rtc.AudioFrame:
    pcm = np.asarray(samples, dtype=np.int16)
    return rtc.AudioFrame(
        data=pcm.tobytes(),
        sample_rate=rate,
        num_channels=channels,
        samples_per_channel=len(pcm) // channels,
    )


class _StubStream:
    """Deterministic per-call stream stub for testing adapter invariants."""

    instances: ClassVar[list[_StubStream]] = []

    def __init__(self, model_dir: Path, *, num_threads: int = 1, voicebot: bool = False):
        self.model_dir = model_dir
        self.num_threads = num_threads
        self.voicebot = voicebot
        self.closed = False
        self.calls = 0
        self.state_gain = 1.0 if not voicebot else 0.5
        self.emb = np.ones((1, 4), dtype=np.float32)
        _StubStream.instances.append(self)

    def push(self, x: np.ndarray) -> np.ndarray:
        self.calls += 1
        return x * self.state_gain

    def close(self) -> None:
        self.emb.fill(0.0)
        self.closed = True


class _ClippingAndNanStream(_StubStream):
    def push(self, x: np.ndarray) -> np.ndarray:
        out = np.full_like(x, 2.5, dtype=np.float32)
        out[0] = -2.5
        out[1] = np.nan
        out[2] = np.inf
        out[3] = -np.inf
        return out


class _FailingStream(_StubStream):
    def push(self, x: np.ndarray) -> np.ndarray:
        raise RuntimeError("boom")


def test_unavailable_model_triggers_visible_bypass(tmp_path: Path):
    reasons: list[str] = []
    proc = ScicomFrameProcessor("agent", tmp_path, on_bypass=reasons.append)
    assert asyncio.run(proc.prepare_async()) is False
    assert proc.enabled is False
    assert proc.status.bypassed is True
    assert proc.status.active is False
    assert reasons and "Missing" in reasons[0]

    raw = _frame(np.arange(800, dtype=np.int16))
    out = proc._process(raw)
    assert out is raw


def test_checksum_mismatch_rejected(tmp_path: Path):
    for rel in ("config.json", "step.onnx", "enroll.onnx"):
        (tmp_path / rel).write_bytes(b"tampered")
    ok, reason = check_model_dir(tmp_path, require_decoy=False)
    assert ok is False
    assert "Checksum mismatch" in reason


def test_silence_clipping_and_length_preserved(tmp_path: Path):
    proc = ScicomFrameProcessor("agent", tmp_path, stream_factory=_StubStream)
    assert proc.prepare() is True
    assert proc.enabled is True

    silence = _frame(np.zeros(800, dtype=np.int16))
    out_silence = proc._process(silence)
    assert out_silence.samples_per_channel == 800
    assert np.all(np.frombuffer(out_silence.data, dtype=np.int16) == 0)

    clip_proc = ScicomFrameProcessor("agent", tmp_path, stream_factory=_ClippingAndNanStream)
    assert clip_proc.prepare() is True
    clipped = clip_proc._process(_frame(np.ones(800, dtype=np.int16) * 1000))
    arr = np.frombuffer(clipped.data, dtype=np.int16)
    assert len(arr) == 800
    assert arr[0] == -32768
    assert arr[1] == 0
    assert arr[2] == 32767
    assert arr[3] == -32768
    assert arr[4] == 32767


def test_runtime_error_bypasses_without_crashing(tmp_path: Path):
    reasons: list[str] = []
    proc = ScicomFrameProcessor(
        "agent", tmp_path, on_bypass=reasons.append, stream_factory=_FailingStream
    )
    assert proc.prepare() is True
    raw = _frame(np.ones(800, dtype=np.int16) * 500)
    out = proc._process(raw)
    assert out is raw
    assert proc.enabled is False
    assert proc.status.bypassed is True
    assert len(reasons) == 1
    # Subsequent frames bypass silently without duplicating callbacks.
    assert proc._process(raw) is raw
    assert len(reasons) == 1


def test_format_mismatch_passes_through(tmp_path: Path):
    proc = ScicomFrameProcessor("agent", tmp_path, stream_factory=_StubStream)
    assert proc.prepare() is True
    stereo = _frame(np.ones(1600, dtype=np.int16), rate=48000, channels=2)
    assert proc._process(stereo) is stereo


def test_concurrent_calls_have_isolated_state_and_clean_teardown(tmp_path: Path):
    _StubStream.instances.clear()
    p1 = ScicomFrameProcessor("agent", tmp_path, stream_factory=_StubStream)
    p2 = ScicomFrameProcessor("voicebot", tmp_path, stream_factory=_StubStream)
    assert p1.prepare() and p2.prepare()
    assert len(_StubStream.instances) == 2
    s1, s2 = _StubStream.instances
    assert s1 is not s2

    f1 = _frame(np.full(800, 10000, dtype=np.int16))
    f2 = _frame(np.full(800, 10000, dtype=np.int16))

    def run_frames(proc: ScicomFrameProcessor, frame: rtc.AudioFrame) -> list[int]:
        peaks = []
        for _ in range(10):
            res = proc._process(frame)
            peaks.append(int(np.max(np.abs(np.frombuffer(res.data, dtype=np.int16)))))
        return peaks

    with ThreadPoolExecutor(max_workers=2) as pool:
        r1 = pool.submit(run_frames, p1, f1)
        r2 = pool.submit(run_frames, p2, f2)
        assert all(v == 10000 for v in r1.result())
        assert all(v == 5000 for v in r2.result())

    asyncio.run(p1.aclose())
    assert s1.closed is True
    assert np.all(s1.emb == 0.0)
    assert p1.enabled is False
    assert p2.enabled is True
    assert s2.closed is False
    p2._close()
    assert s2.closed is True
    # Idempotent close
    p2._close()


def test_create_isolator_modes(tmp_path: Path):
    assert create_isolator("off", tmp_path) is None
    proc = create_isolator("agent", tmp_path)
    assert isinstance(proc, ScicomFrameProcessor) and proc.mode == "agent"
    bot = create_isolator("voicebot", tmp_path)
    assert isinstance(bot, ScicomFrameProcessor) and bot.mode == "voicebot"
    with pytest.raises(ValueError):
        create_isolator("unknown", tmp_path)


def test_real_model_smoke_if_installed():
    from apps import config

    model_dir = config.voice_isolator_dir()
    if not config.voice_isolator_ready(model_dir, "voicebot"):
        pytest.skip("Local Scicom model not installed in .local/")
    for mode in ("agent", "voicebot"):
        proc = create_isolator(mode, model_dir)
        assert proc is not None
        assert asyncio.run(proc.prepare_async()) is True
        assert proc.enabled is True
        for _ in range(4):
            out = proc._process(_frame(np.zeros(800, dtype=np.int16)))
            assert out.samples_per_channel == 800
            assert np.all(np.frombuffer(out.data, dtype=np.int16) == 0)
        asyncio.run(proc.aclose())
        assert proc.enabled is False
