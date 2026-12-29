"""In-process mixed WAV recorder for live voice calls (caller + agent audio)."""

from __future__ import annotations

import re
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

SAMPLE_RATE = 16000
_SAFE_NAME = re.compile(r"[^A-Za-z0-9_.-]+")


@dataclass(frozen=True)
class RecordingResult:
    storage_key: str
    content_type: str
    duration_seconds: int
    size_bytes: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "storage_key": self.storage_key,
            "content_type": self.content_type,
            "duration_seconds": self.duration_seconds,
            "size_bytes": self.size_bytes,
        }


def _to_mono_16k(pcm_bytes: bytes | memoryview, sample_rate: int, num_channels: int) -> np.ndarray:
    """Convert raw int16 PCM bytes to a 16 kHz mono int16 numpy array."""
    raw = np.frombuffer(pcm_bytes, dtype=np.int16)
    if raw.size == 0:
        return raw
    if num_channels > 1:
        usable = (raw.size // num_channels) * num_channels
        if usable == 0:
            return np.empty(0, dtype=np.int16)
        mono = raw[:usable].reshape(-1, num_channels).astype(np.float32).mean(axis=1)
    else:
        mono = raw.astype(np.float32)

    if sample_rate and sample_rate != SAMPLE_RATE and mono.size > 1:
        target_len = max(1, round(mono.size * SAMPLE_RATE / sample_rate))
        x_old = np.linspace(0.0, 1.0, mono.size, endpoint=False)
        x_new = np.linspace(0.0, 1.0, target_len, endpoint=False)
        mono = np.interp(x_new, x_old, mono).astype(np.float32)

    return np.clip(np.round(mono), -32768, 32767).astype(np.int16)


def safe_recording_filename(room_name: str) -> str:
    cleaned = _SAFE_NAME.sub("_", room_name.strip()).strip("._") or "call"
    return f"{cleaned}.wav"


class CallAudioRecorder:
    """Captures caller and agent LiveKit audio frames and mixes them to a 16 kHz mono WAV."""

    def __init__(self, *, clock=time.monotonic) -> None:
        self._clock = clock
        self._t0 = float(clock())
        self._caller_cursor = 0
        self._agent_cursor = 0
        self._caller_segments: list[tuple[int, np.ndarray]] = []
        self._agent_segments: list[tuple[int, np.ndarray]] = []

    def _now_sample(self) -> int:
        return max(0, int((float(self._clock()) - self._t0) * SAMPLE_RATE))

    def record_caller_frame(self, frame: Any) -> None:
        pcm = _to_mono_16k(
            frame.data,
            int(getattr(frame, "sample_rate", SAMPLE_RATE)),
            int(getattr(frame, "num_channels", 1)),
        )
        if pcm.size == 0:
            return
        now_s = self._now_sample()
        # Resync on gaps > 200 ms so silence aligns with wall-clock time.
        if now_s > self._caller_cursor + 3200:
            self._caller_cursor = now_s
        self._caller_segments.append((self._caller_cursor, pcm))
        self._caller_cursor += pcm.size

    def record_agent_frame(self, frame: Any) -> None:
        pcm = _to_mono_16k(
            frame.data,
            int(getattr(frame, "sample_rate", SAMPLE_RATE)),
            int(getattr(frame, "num_channels", 1)),
        )
        if pcm.size == 0:
            return
        now_s = self._now_sample()
        start = max(self._agent_cursor, now_s)
        self._agent_segments.append((start, pcm))
        self._agent_cursor = start + pcm.size

    def truncate_agent_at_now(self) -> None:
        """Drop unplayed buffered agent TTS audio after wall-clock now (e.g. on barge-in)."""
        cutoff = self._now_sample()
        trimmed: list[tuple[int, np.ndarray]] = []
        for start, seg in self._agent_segments:
            if start >= cutoff:
                continue
            end = start + seg.size
            if end > cutoff:
                trimmed.append((start, seg[: cutoff - start]))
            else:
                trimmed.append((start, seg))
        self._agent_segments = trimmed
        self._agent_cursor = min(self._agent_cursor, cutoff)

    def has_audio(self) -> bool:
        return bool(self._caller_segments or self._agent_segments)

    def save(self, directory: Path, room_name: str) -> RecordingResult | None:
        if not self.has_audio():
            return None

        total_samples = 0
        for start, seg in self._caller_segments:
            total_samples = max(total_samples, start + seg.size)
        for start, seg in self._agent_segments:
            total_samples = max(total_samples, start + seg.size)
        if total_samples == 0:
            return None

        mix = np.zeros(total_samples, dtype=np.int32)
        for start, seg in self._caller_segments:
            mix[start : start + seg.size] += seg.astype(np.int32)
        for start, seg in self._agent_segments:
            mix[start : start + seg.size] += seg.astype(np.int32)

        pcm_out = np.clip(mix, -32768, 32767).astype(np.int16)
        directory.mkdir(parents=True, exist_ok=True)
        filename = safe_recording_filename(room_name)
        out_path = directory / filename
        with wave.open(str(out_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SAMPLE_RATE)
            wf.writeframes(pcm_out.tobytes())

        duration_sec = max(1, round(total_samples / SAMPLE_RATE))
        return RecordingResult(
            storage_key=filename,
            content_type="audio/wav",
            duration_seconds=duration_sec,
            size_bytes=out_path.stat().st_size,
        )
