"""Plivo Bidirectional Audio <Stream> WebSocket bridge to LiveKit voice agent."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import time
from datetime import timedelta
from typing import Any
from uuid import uuid4

import numpy as np
from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from livekit import api, rtc

from apps import config

logger = logging.getLogger(__name__)
router = APIRouter(tags=["telephony"])

STREAM_SAMPLE_RATE = 16000
STREAM_CHANNELS = 1
FRAME_SAMPLES = 160  # 10 ms at 16 kHz (native WebRTC APM frame size)
FRAME_BYTES = FRAME_SAMPLES * 2  # int16 mono = 320 bytes
OUTBOUND_BATCH_BYTES = 320 * 2  # 20 ms chunks = 640 bytes (native telephony cadence)
STREAM_TOKEN_TTL_SECONDS = 120
_SAFE_UUID = re.compile(r"[^A-Za-z0-9_-]+")


def _boost_pstn_pcm(pcm_bytes: bytes, gain: float) -> bytes:
    """Apply gentle gain boost with clipping to quiet PSTN inbound PCM16 audio."""
    if gain <= 1.0 or not pcm_bytes:
        return pcm_bytes
    samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
    boosted = np.clip(samples * gain, -32768.0, 32767.0).astype(np.int16)
    return boosted.tobytes()


def create_stream_token(
    *,
    call_uuid: str,
    caller: str,
    auth_token: str,
    now_ts: int | None = None,
) -> str:
    """Create a short-lived HMAC-SHA256 token authorizing a Plivo <Stream> WebSocket."""
    exp = (int(time.time()) if now_ts is None else int(now_ts)) + STREAM_TOKEN_TTL_SECONDS
    payload = json.dumps(
        {"call_uuid": call_uuid or uuid4().hex, "caller": caller or "unknown", "exp": exp},
        separators=(",", ":"),
    ).encode("utf-8")
    body = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    sig = hmac.new(auth_token.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    sig_b64 = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return f"{body}.{sig_b64}"


def verify_stream_token(
    token: str,
    auth_token: str,
    now_ts: int | None = None,
) -> dict[str, Any] | None:
    """Verify a Plivo <Stream> WebSocket token and return its claims, or None if invalid."""
    if not token or not auth_token or "." not in token:
        return None
    body, _, sig_b64 = token.partition(".")
    expected = hmac.new(auth_token.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    expected_b64 = base64.urlsafe_b64encode(expected).decode("ascii").rstrip("=")
    if not hmac.compare_digest(expected_b64, sig_b64):
        return None
    try:
        padded = body + "=" * (-len(body) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None
    now = int(time.time()) if now_ts is None else int(now_ts)
    if not isinstance(claims, dict) or int(claims.get("exp", 0)) <= now:
        return None
    return claims


def _safe_room_name(call_uuid: str) -> str:
    cleaned = _SAFE_UUID.sub("-", (call_uuid or "").strip()).strip("-")
    return f"call-plivo-{cleaned or uuid4().hex[:12]}"


def _build_livekit_token(room_name: str, caller_label: str) -> str:
    identity = f"plivo-{_SAFE_UUID.sub('', caller_label)[-8:] or uuid4().hex[:8]}"
    return (
        api.AccessToken()
        .with_identity(identity)
        .with_metadata(json.dumps({"caller_phone": caller_label}))
        .with_ttl(timedelta(minutes=20))
        .with_grants(
            api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_publish_sources=["microphone"],
                can_subscribe=True,
                can_publish_data=False,
            )
        )
        .with_room_config(
            api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=config.AGENT)])
        )
        .to_jwt()
    )


@router.websocket("/api/telephony/plivo/stream")
async def plivo_audio_stream(
    websocket: WebSocket,
    token: str = Query(default=""),
) -> None:
    """Bridge Plivo Bidirectional <Stream> (audio/x-l16;rate=16000) to a LiveKit agent room."""
    auth_token = os.getenv("PLIVO_AUTH_TOKEN", "").strip()
    claims = verify_stream_token(token, auth_token)
    if claims is None:
        await websocket.close(code=1008, reason="Invalid or expired stream token")
        return

    livekit_url = os.getenv("LIVEKIT_URL", "").strip()
    if not livekit_url:
        await websocket.close(code=1011, reason="LiveKit URL not configured")
        return

    await websocket.accept()
    call_uuid = str(claims.get("call_uuid") or uuid4().hex[:12])
    caller = str(claims.get("caller") or "caller")
    room_name = _safe_room_name(call_uuid)
    logger.info("Plivo stream accepted: room=%s", room_name)

    room = rtc.Room()
    source = rtc.AudioSource(STREAM_SAMPLE_RATE, STREAM_CHANNELS)
    outbound_tasks: set[asyncio.Task[None]] = set()
    ws_closed = asyncio.Event()
    stream_id_box: list[str] = [""]
    agent_speaking_box: list[bool] = [False]
    out_buf = bytearray()

    async def _send_clear_audio() -> None:
        out_buf.clear()
        if ws_closed.is_set() or not stream_id_box[0]:
            return
        try:
            await websocket.send_text(
                json.dumps({"event": "clearAudio", "streamId": stream_id_box[0]})
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("Plivo clearAudio skipped for %s: %s", room_name, exc)

    async def _forward_agent_track(track: rtc.Track) -> None:
        audio_stream = rtc.AudioStream(
            track,
            sample_rate=STREAM_SAMPLE_RATE,
            num_channels=STREAM_CHANNELS,
        )
        try:
            async for event in audio_stream:
                if ws_closed.is_set():
                    break
                pcm_bytes = bytes(event.frame.data)
                if not pcm_bytes:
                    continue
                out_buf.extend(pcm_bytes)
                while len(out_buf) >= OUTBOUND_BATCH_BYTES:
                    chunk = bytes(out_buf[:OUTBOUND_BATCH_BYTES])
                    del out_buf[:OUTBOUND_BATCH_BYTES]
                    msg: dict[str, Any] = {
                        "event": "playAudio",
                        "media": {
                            "contentType": "audio/x-l16",
                            "sampleRate": STREAM_SAMPLE_RATE,
                            "payload": base64.b64encode(chunk).decode("ascii"),
                        },
                    }
                    if stream_id_box[0]:
                        msg["streamId"] = stream_id_box[0]
                    await websocket.send_text(json.dumps(msg))
            if out_buf and not ws_closed.is_set():
                msg = {
                    "event": "playAudio",
                    "media": {
                        "contentType": "audio/x-l16",
                        "sampleRate": STREAM_SAMPLE_RATE,
                        "payload": base64.b64encode(bytes(out_buf)).decode("ascii"),
                    },
                }
                if stream_id_box[0]:
                    msg["streamId"] = stream_id_box[0]
                await websocket.send_text(json.dumps(msg))
        except (WebSocketDisconnect, RuntimeError):
            ws_closed.set()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Plivo outbound audio forward stopped for %s: %s", room_name, exc)
        finally:
            await audio_stream.aclose()

    @room.on("track_subscribed")
    def _on_track_subscribed(
        track: rtc.Track,
        _publication: rtc.RemoteTrackPublication,
        _participant: rtc.RemoteParticipant,
    ) -> None:
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            task = asyncio.create_task(_forward_agent_track(track))
            outbound_tasks.add(task)
            task.add_done_callback(outbound_tasks.discard)

    @room.on("data_received")
    def _on_data_received(packet: rtc.DataPacket) -> None:
        if packet.topic != "trial":
            return
        try:
            payload = json.loads(packet.data.decode("utf-8"))
        except Exception:  # noqa: BLE001
            return
        if "agentSpeaking" in payload:
            agent_speaking_box[0] = bool(payload["agentSpeaking"])
        if payload.get("clearAudio") or (payload.get("callerSpeaking") and agent_speaking_box[0]):
            agent_speaking_box[0] = False
            asyncio.create_task(_send_clear_audio())

    @room.on("participant_disconnected")
    def _on_agent_left(_participant: rtc.RemoteParticipant) -> None:
        # When Dhvani ends the call (end_call tool or 3-min cap), close Plivo WS to hang up.
        if not ws_closed.is_set():
            ws_closed.set()
            asyncio.create_task(websocket.close(code=1000, reason="Call ended by agent"))

    pcm_buf = bytearray()
    inbound_gain = float(os.getenv("MYMANE_PLIVO_INBOUND_GAIN", "1.0"))
    # Lightweight high-pass filter only: removes DC offset and 50 Hz telecom hum without
    # double-denoising or distorting soft consonants before the agent-mode ONNX isolator.
    apm = rtc.AudioProcessingModule(
        echo_cancellation=False,
        noise_suppression=False,
        high_pass_filter=True,
        auto_gain_control=False,
    )
    try:
        lk_token = _build_livekit_token(room_name, caller)
        await room.connect(livekit_url, lk_token)
        local_track = rtc.LocalAudioTrack.create_audio_track("plivo-mic", source)
        await room.local_participant.publish_track(
            local_track,
            rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE),
        )

        while True:
            raw = await websocket.receive_text()
            data = json.loads(raw)
            ev = data.get("event")
            if ev == "start":
                start_info = data.get("start") or {}
                stream_id_box[0] = str(start_info.get("streamId") or data.get("streamId") or "")
                logger.info(
                    "Plivo stream started: room=%s streamId=%s", room_name, stream_id_box[0]
                )
            elif ev == "media":
                media = data.get("media") or {}
                b64 = media.get("payload")
                if not b64:
                    continue
                pcm_buf.extend(base64.b64decode(b64))
                while len(pcm_buf) >= FRAME_BYTES:
                    chunk = bytes(pcm_buf[:FRAME_BYTES])
                    del pcm_buf[:FRAME_BYTES]
                    frame = rtc.AudioFrame(
                        data=_boost_pstn_pcm(chunk, inbound_gain),
                        sample_rate=STREAM_SAMPLE_RATE,
                        num_channels=STREAM_CHANNELS,
                        samples_per_channel=FRAME_SAMPLES,
                    )
                    apm.process_stream(frame)
                    await source.capture_frame(frame)
            elif ev == "stop":
                logger.info("Plivo stream stopped by carrier: room=%s", room_name)
                break
    except WebSocketDisconnect:
        logger.info("Plivo stream WebSocket disconnected: room=%s", room_name)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Plivo stream bridge error for %s: %s", room_name, exc)
    finally:
        ws_closed.set()
        for t in list(outbound_tasks):
            t.cancel()
        if outbound_tasks:
            await asyncio.gather(*outbound_tasks, return_exceptions=True)
        await room.disconnect()
        logger.info("Plivo stream closed and room disconnected: room=%s", room_name)
