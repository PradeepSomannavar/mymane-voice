"""Local primary-speaker voice isolation for LiveKit audio input.

Streaming ONNX logic adapted from Scicom-intl/voice-isolator-cpu
(revision e5799ee4a33539658cc349a6d1b063694e382e87), Apache License 2.0.
Optional voicebot decoy clip uses LibriTTS-R under CC BY 4.0.
See THIRD_PARTY_NOTICES.md for full attribution and license terms.

Per-call state (attention rings, LSTM states, history buffer and live speaker
embedding) is created per processor instance, never persisted, never shared
across calls, and cleared on close.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import numpy as np
from livekit import rtc

logger = logging.getLogger(__name__)

IsolatorMode = Literal["off", "agent", "voicebot"]
ActiveIsolatorMode = Literal["agent", "voicebot"]

SAMPLE_RATE = 16000
CHANNELS = 1
HOP_SAMPLES = 160  # 10 ms at 16 kHz (model look-ahead delay)

LOUD_WITHIN = 15.0
ARRIVE_HOLD = 15.0
JUMP_DB = 6.0
JUMP_MAX = 10.0

PINNED_FILES: dict[str, str] = {
    "config.json": "e3510077fd3898a3974b29daa0abd037e7b10749400360297ccbf8762e5f803f",
    "step.onnx": "c5c820d8ae51474adca5bbee32e0a6a3f567987af5e0d2f7a4a88125e534d02c",
    "enroll.onnx": "221dfa6d435d7ec996013a5f3110c6c8e9f59e02bbb7d6831331b36c4ded6029",
}
DECOY_REL = "resources/voicebot_decoy.npy"
DECOY_SHA256 = "ad02386dd88d7a92276b5be23237ecd67c746a9dd1b10c7faaa75622383b1b7b"

_DECOY_EMB: dict[tuple[str, int], np.ndarray] = {}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_model_dir(model_dir: Path, *, require_decoy: bool = False) -> tuple[bool, str]:
    """Verify required model files exist and match pinned SHA-256 checksums."""
    required = dict(PINNED_FILES)
    if require_decoy:
        required[DECOY_REL] = DECOY_SHA256
    for rel, expected in required.items():
        path = model_dir / rel
        if not path.is_file():
            return False, f"Missing {rel}. Run python scripts/voice_isolator_setup.py."
        if _sha256_file(path) != expected:
            return False, f"Checksum mismatch for {rel}. Re-run voice_isolator_setup.py."
    return True, ""


def model_ready(model_dir: Path, mode: str) -> bool:
    """Fast presence check for status reporting without hashing on every poll."""
    if mode == "off":
        return True
    if mode not in ("agent", "voicebot"):
        return False
    required = list(PINNED_FILES) + ([DECOY_REL] if mode == "voicebot" else [])
    return all((model_dir / rel).is_file() for rel in required)


def parse_gate(spec: Any) -> dict[str, Any] | None:
    if spec is None or str(spec) in ("", "off"):
        return None
    parts = str(spec).split(":")
    return {
        "theta": float(parts[0]),
        "hold": int(parts[1]) if len(parts) > 1 and parts[1] else 10,
        "theta_off": float(parts[2]) if len(parts) > 2 and parts[2] else None,
        "keep_db": float(parts[3]) if len(parts) > 3 and parts[3] else None,
    }


@lru_cache(maxsize=4)
def _decoy_clip(decoy_path: str) -> np.ndarray:
    return np.load(decoy_path).astype(np.float32) / 32768.0


@lru_cache(maxsize=4)
def load_model(model_dir: str, num_threads: int = 1) -> tuple[dict[str, Any], Any, Any]:
    """Load and cache read-only ONNX Runtime sessions shared across calls."""
    import onnxruntime as ort

    directory = Path(model_dir)
    ok, reason = check_model_dir(directory, require_decoy=False)
    if not ok:
        raise FileNotFoundError(reason)
    cfg = json.loads((directory / "config.json").read_text(encoding="utf-8"))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = num_threads
    opts.inter_op_num_threads = 1
    opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    providers = ["CPUExecutionProvider"]
    step = ort.InferenceSession(str(directory / cfg["step_file"]), opts, providers=providers)
    enroll = ort.InferenceSession(str(directory / cfg["enroll_file"]), opts, providers=providers)
    return cfg, step, enroll


def serve_settings(cfg: dict[str, Any], voicebot: bool = False) -> dict[str, Any]:
    serve = dict(cfg.get("serve") or {})
    mode = serve.pop("voicebot", None) or {}
    if voicebot:
        serve.update(mode)
    return serve


def _sqrt_hann(n: int) -> np.ndarray:
    w = 0.5 - 0.5 * np.cos(2.0 * np.pi * np.arange(n, dtype=np.float64) / n)
    return np.sqrt(w).astype(np.float32)


class OnnxStream:
    """One call's streaming state. Call `push` with 16 kHz float32 audio, `close` at disconnect."""

    def __init__(
        self,
        model_dir: str | Path,
        *,
        num_threads: int = 1,
        voicebot: bool = False,
        max_frames: int = 8,
        loud_s: float = 3.0,
        step_s: float = 0.5,
        jump_db: float = JUMP_DB,
        jump_max: float = JUMP_MAX,
    ) -> None:
        directory = Path(model_dir)
        if voicebot:
            ok, reason = check_model_dir(directory, require_decoy=True)
            if not ok:
                raise FileNotFoundError(reason)
        self.cfg, self.step, self.enc = load_model(str(directory), num_threads)
        c = self.cfg
        self.win: int = c["win"]
        self.hop: int = c["hop"]
        self.delay: int = self.win - self.hop
        self.window: int = c["window"]
        self.ring_len: int = c["window"] - 1
        self.layers: int = c["layers"]
        self.heads: int = c["heads"]
        self.hd: int = c["head_dim"]
        self.w = _sqrt_hann(self.win)
        ola = np.zeros(self.win)
        for k in range(0, self.win, self.hop):
            ola += np.roll(self.w.astype(np.float64) ** 2, k)
        self.norm = float(ola.mean())
        self.inv = c["rope_base"] ** (-np.arange(0, self.hd, 2, dtype=np.float64) / self.hd)
        self.null = np.asarray(c["null"], np.float32)[None]
        self.max_frames = max_frames

        serve = serve_settings(c, voicebot)
        self.clip = serve.get("enroll", "loud") != "none"
        self.live = self.clip or voicebot
        loud_within = float(serve.get("loud_within", LOUD_WITHIN))
        if not self.clip:
            loud_within = min(loud_within, jump_max)
        arrive_db = serve.get("arrive_db")
        self.arrive_db: float | None = None if arrive_db is None else float(arrive_db)
        self.arrive_hold = float(serve.get("arrive_hold", ARRIVE_HOLD))
        self.loud_s = loud_s
        self.loud_until = loud_within + step_s
        self.step_n = int(step_s * SAMPLE_RATE)
        self.voicebot = voicebot
        self.jump_db = jump_db
        self.jump_max = jump_max

        self.n_states = len(c["states"])
        self.gate_out = bool(c.get("gate_out"))
        self.gate = parse_gate(serve.get("gate"))
        if self.gate is not None:
            if not self.gate_out:
                raise ValueError("Model config requested presence gate without gate_out")
            self.g_th = np.float32(self.gate["theta"])
            self.g_th_off = np.float32(self.gate["theta_off"] or self.gate["theta"])
            self.w2 = self.w * self.w
            self.wait_keep = int(serve.get("wait_keep", 1))

        self.start = self.null
        if voicebot:
            key = (str(directory), num_threads)
            if key not in _DECOY_EMB:
                _DECOY_EMB[key] = self.embed(_decoy_clip(str(directory / DECOY_REL)))
            self.start = _DECOY_EMB[key]
        self.reset()

    def reset(self) -> None:
        self.inbuf = np.zeros(self.delay, np.float32)
        self.outbuf = np.zeros(self.delay, np.float32)
        ring = (1, self.heads, self.ring_len, self.hd)
        self.k = [np.zeros(ring, np.float32) for _ in range(self.layers)]
        self.v = [np.zeros(ring, np.float32) for _ in range(self.layers)]
        self.pos = np.full(self.ring_len, -1, np.int64)
        self.t = 0
        self.states = {s["name"]: np.zeros(s["shape"], np.float32) for s in self.cfg["states"]}
        self.emb = self.start.copy()
        self.enrolled_at: float | None = None
        self.arrived_at: float | None = None
        self.waiting = self.voicebot
        self.pending = np.zeros(0, np.float32)
        self.n_in = 0
        self.g_since = 1 << 30
        self.g_prev = np.float32(0.0)
        self.g_krun = 0
        n_hist = int(self.loud_until * SAMPLE_RATE) + self.step_n
        self.hist: np.ndarray | None = np.zeros(n_hist, np.float32) if self.live else None
        self.loud_st: tuple[int, int] | None = None

    def close(self) -> None:
        """Clear all per-call buffers and speaker enrollment vectors."""
        if self.emb is not None:
            self.emb.fill(0.0)
        if self.hist is not None:
            self.hist.fill(0.0)
        self.k = []
        self.v = []
        self.states = {}
        self.hist = None
        self.pending = np.zeros(0, np.float32)
        self.inbuf = np.zeros(0, np.float32)
        self.outbuf = np.zeros(0, np.float32)

    def embed(self, clip: np.ndarray) -> np.ndarray:
        x = np.asarray(clip, np.float32)
        length = len(x)
        x = np.pad(x, (self.delay, self.delay + (-length) % self.hop))
        frames = (len(x) - self.win) // self.hop + 1
        idx = np.arange(frames)[:, None] * self.hop + np.arange(self.win)[None]
        spec = np.fft.rfft(x[idx] * self.w, n=self.win)
        logp = np.log((spec.real**2 + spec.imag**2) + 1e-8).astype(np.float32)[None]
        valid = np.arange(frames) < min(frames, max(1, length // self.hop))
        mask = valid.astype(np.float32)[None]
        emb = self.enc.run(None, {"logpow": logp, "mask": mask})[0]
        return np.asarray(emb, np.float32)

    def push(self, x: np.ndarray) -> np.ndarray:
        self.pending = np.concatenate([self.pending, np.asarray(x, np.float32)])
        out = []
        while len(self.pending) >= self.hop:
            n = min(len(self.pending) // self.hop, self.max_frames)
            if self.live and self.n_in < self.loud_until * SAMPLE_RATE:
                n = min(n, (self.step_n - self.n_in % self.step_n) // self.hop)
            chunk = self.pending[: n * self.hop]
            self.pending = self.pending[n * self.hop :]
            out.append(self._step(chunk))
            if self.live and self.hist is not None and self.n_in < len(self.hist):
                m = min(len(chunk), len(self.hist) - self.n_in)
                self.hist[self.n_in : self.n_in + m] = chunk[:m]
            self.n_in += len(chunk)
            if self.live and self.n_in % self.step_n == 0:
                self._loud_rule()
        return np.concatenate(out) if out else np.zeros(0, np.float32)

    def _loud_rule(self) -> None:
        if self.hist is None:
            return
        t = self.n_in / SAMPLE_RATE
        if not (self.loud_s <= t <= self.loud_until):
            return
        if self.arrived_at is not None and t > self.arrived_at + self.arrive_hold:
            return
        m = self.n_in // self.hop
        w = int(min(self.loud_s, t) * SAMPLE_RATE / self.hop)
        if m < w:
            return
        e = (self.hist[: m * self.hop].reshape(m, self.hop) ** 2).mean(1)
        energy_sum = np.convolve(e, np.ones(w), "valid")
        st = int(energy_sum.argmax())
        jump = 10 * np.log10((energy_sum[st] + 1e-12) / (energy_sum[0] + 1e-12))
        if self.arrive_db is not None and self.arrived_at is None and jump >= self.arrive_db:
            self.arrived_at = t
        if self.voicebot and self.loud_st is None and t < self.jump_max and jump < self.jump_db:
            return
        if not self.clip:
            self.emb = self.null.copy()
            self.waiting, self.live, self.enrolled_at = False, False, t
            return
        if (st, w) != self.loud_st:
            self.emb = self.embed(self.hist[st * self.hop : (st + w) * self.hop])
            self.loud_st = (st, w)
            self.waiting = False
            if self.enrolled_at is None:
                self.enrolled_at = t

    def _step(self, chunk: np.ndarray) -> np.ndarray:
        hop, win, ring_len = self.hop, self.win, self.ring_len
        count = len(chunk) // hop
        x = np.concatenate([self.inbuf, chunk])
        self.inbuf = x[-self.delay :].copy()
        frames = x[np.arange(count)[:, None] * hop + np.arange(win)[None]] * self.w
        spec = np.fft.rfft(frames, n=win)
        p = self.t + np.arange(count)
        ang = np.remainder(p[:, None].astype(np.float64) * self.inv[None], 2.0 * np.pi)
        old = (self.pos[None] >= 0) & (self.pos[None] > p[:, None] - self.window)
        new = np.arange(count)[None] <= np.arange(count)[:, None]
        allowed = np.concatenate([old, new], 1)
        bias = np.where(allowed, 0.0, -1e9).astype(np.float32)[None, None]
        feed: dict[str, Any] = {
            "re": spec.real.astype(np.float32)[None],
            "im": spec.imag.astype(np.float32)[None],
            "emb": self.emb,
            "cos": np.cos(ang).astype(np.float32),
            "sin": np.sin(ang).astype(np.float32),
            "bias": bias,
            **self.states,
        }
        for i in range(self.layers):
            feed[f"k{i}"] = self.k[i]
            feed[f"v{i}"] = self.v[i]
        outs = self.step.run(None, feed)
        yre, yim, knew, vnew = outs[:4]
        st = outs[4 : 4 + self.n_states]
        self.states = {s["name"]: v for s, v in zip(self.cfg["states"], st)}
        slots = p % ring_len
        for i in range(self.layers):
            self.k[i][:, :, slots] = knew[i]
            self.v[i][:, :, slots] = vnew[i]
        self.pos[slots] = p
        self.t += count
        y = np.fft.irfft(yre[0] + 1j * yim[0], n=win).astype(np.float32)
        y *= self.w / self.norm
        acc = np.zeros((count - 1) * hop + win, np.float32)
        acc[: self.delay] += self.outbuf
        for c in range(count):
            acc[c * hop : c * hop + win] += y[c]
        self.outbuf = acc[count * hop :].copy()
        out = acc[: count * hop]
        if self.gate is not None:
            out = self._gate_out(out, x[: count * hop], outs[4 + self.n_states][0])
        return out

    def _gate_out(self, out: np.ndarray, line: np.ndarray, logit: np.ndarray) -> np.ndarray:
        assert self.gate is not None
        hop, g = self.hop, self.gate
        count = len(out) // hop
        keep = None
        if g["keep_db"] is not None:
            eo = (out.reshape(count, hop) ** 2).mean(1)
            ei = (line.astype(np.float32).reshape(count, hop) ** 2).mean(1)
            q = np.float32(32768.0**-2)
            eps = np.float32(1e-3) * q
            keep = (ei > q) & (10 * np.log10((eo + eps) / (ei + eps)) >= -np.float32(g["keep_db"]))
        with np.errstate(over="ignore"):
            z = np.exp(-np.asarray(logit, np.float32))
            p = (np.float32(1.0) / (np.float32(1.0) + z)).astype(np.float32)
        gate_open = np.empty(count, np.float32)
        since, hold = self.g_since, g["hold"]
        is_open = since <= hold
        need = 1 if not self.waiting else (self.wait_keep or (1 << 30))
        for t in range(count):
            heard = bool(p[t] >= (self.g_th_off if is_open else self.g_th))
            if keep is not None:
                self.g_krun = self.g_krun + 1 if bool(keep[t]) else 0
                if self.g_krun >= need:
                    heard = True
            since = 0 if heard else since + 1
            is_open = since <= hold
            gate_open[t] = 1.0 if is_open else 0.0
        self.g_since = since
        gp = np.concatenate([[self.g_prev], gate_open[:-1]]).astype(np.float32)
        self.g_prev = gate_open[-1]
        env = gp[:, None] * self.w2[hop:] + gate_open[:, None] * self.w2[:hop]
        return out * env.reshape(-1)


@dataclass
class IsolatorStatus:
    mode: IsolatorMode
    active: bool
    bypassed: bool
    reason: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "active": self.active,
            "bypassed": self.bypassed,
            "reason": self.reason,
        }


class ScicomFrameProcessor(rtc.FrameProcessor[rtc.AudioFrame]):
    """Per-call LiveKit audio FrameProcessor wrapping Scicom voice-isolator-cpu."""

    def __init__(
        self,
        mode: ActiveIsolatorMode,
        model_dir: Path,
        *,
        on_bypass: Callable[[str], None] | None = None,
        stream_factory: Callable[..., Any] = OnnxStream,
    ) -> None:
        self.mode: ActiveIsolatorMode = mode
        self.model_dir = Path(model_dir)
        self._on_bypass = on_bypass
        self._stream_factory = stream_factory
        self._stream: Any = None
        self._enabled = False
        self._closed = False
        self._bypassed = False
        self._bypass_reason = ""
        self._format_warned = False
        self.frames_processed = 0
        self.total_process_s = 0.0
        self.max_process_s = 0.0

    @property
    def enabled(self) -> bool:
        return self._enabled and not self._closed

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = bool(value) and self._stream is not None and not self._closed

    @property
    def status(self) -> IsolatorStatus:
        return IsolatorStatus(
            mode=self.mode,
            active=self.enabled,
            bypassed=self._bypassed,
            reason=self._bypass_reason,
        )

    def _trigger_bypass(self, reason: str) -> None:
        if self._bypassed:
            return
        self._bypassed = True
        self._bypass_reason = reason
        self._enabled = False
        logger.warning("Voice isolation bypassed (%s): %s", self.mode, reason)
        if self._on_bypass:
            self._on_bypass(reason)

    def prepare(self) -> bool:
        """Load shared ONNX sessions and initialize this call's isolated stream."""
        if self._closed:
            return False
        try:
            self._stream = self._stream_factory(
                self.model_dir,
                num_threads=1,
                voicebot=self.mode == "voicebot",
            )
            self._enabled = True
            return True
        except (
            OSError,
            ValueError,
            RuntimeError,
            ImportError,
            KeyError,
            json.JSONDecodeError,
        ) as exc:
            self._stream = None
            self._trigger_bypass(str(exc) or exc.__class__.__name__)
            return False

    async def prepare_async(self) -> bool:
        """Prepare model sessions off the asyncio event loop."""
        return await asyncio.to_thread(self.prepare)

    def _process(self, frame: rtc.AudioFrame) -> rtc.AudioFrame:
        if not self.enabled or self._stream is None:
            return frame
        if frame.samples_per_channel <= 0:
            return frame
        if frame.sample_rate != SAMPLE_RATE or frame.num_channels != CHANNELS:
            if not self._format_warned:
                self._format_warned = True
                logger.warning(
                    "Voice isolation expects %d Hz mono, received %d Hz %d ch; passing through",
                    SAMPLE_RATE,
                    frame.sample_rate,
                    frame.num_channels,
                )
            return frame
        started = time.perf_counter()
        try:
            pcm = np.frombuffer(frame.data, dtype=np.int16)
            floats = pcm.astype(np.float32) / 32768.0
            isolated = self._stream.push(floats)
            if len(isolated) == 0:
                out_pcm = np.zeros(frame.samples_per_channel, dtype=np.int16)
            else:
                safe = np.nan_to_num(isolated, nan=0.0, posinf=1.0, neginf=-1.0)
                out_pcm = np.clip(np.rint(safe * 32768.0), -32768, 32767).astype(np.int16)
            elapsed = time.perf_counter() - started
            self.frames_processed += 1
            self.total_process_s += elapsed
            self.max_process_s = max(self.max_process_s, elapsed)
            return rtc.AudioFrame(
                data=out_pcm.tobytes(),
                sample_rate=frame.sample_rate,
                num_channels=frame.num_channels,
                samples_per_channel=len(out_pcm),
            )
        except (RuntimeError, ValueError, TypeError) as exc:
            self._trigger_bypass(f"Runtime isolation error: {exc.__class__.__name__}")
            return frame

    def _close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._enabled = False
        if self._stream is not None:
            try:
                self._stream.close()
            finally:
                self._stream = None
        if self.frames_processed:
            avg_ms = (self.total_process_s / self.frames_processed) * 1000.0
            logger.info(
                "Voice isolation (%s) closed: %d frames, avg %.2f ms/frame, max %.2f ms/frame",
                self.mode,
                self.frames_processed,
                avg_ms,
                self.max_process_s * 1000.0,
            )

    async def aclose(self) -> None:
        self._close()


def create_isolator(
    mode: str,
    model_dir: Path,
    *,
    on_bypass: Callable[[str], None] | None = None,
) -> ScicomFrameProcessor | None:
    """Create a per-call isolator processor, or None when isolation is off."""
    if mode == "off":
        return None
    if mode == "agent":
        return ScicomFrameProcessor("agent", model_dir, on_bypass=on_bypass)
    if mode == "voicebot":
        return ScicomFrameProcessor("voicebot", model_dir, on_bypass=on_bypass)
    raise ValueError(f"Unsupported voice isolator mode: {mode}")
