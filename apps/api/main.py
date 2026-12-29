"""Loopback-only M1 playground. Never expose this unauthenticated service publicly."""

import os
import time
from datetime import timedelta
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from livekit import api
from starlette.middleware.trustedhost import TrustedHostMiddleware

from apps import config
from apps.api.agent_config import router as agent_config_router
from apps.api.calls import router as calls_router
from apps.api.customers import router as customers_router
from apps.api.onboarding import router as onboarding_router
from apps.api.plivo_stream import router as plivo_stream_router
from apps.api.properties import router as properties_router
from apps.api.telephony import router as telephony_router

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
_allowed_hosts = ["127.0.0.1", "localhost"]
_public_host = urlsplit(os.getenv("MYMANE_PUBLIC_API_BASE_URL", "").strip()).hostname
if _public_host and _public_host not in _allowed_hosts:
    _allowed_hosts.append(_public_host)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=_allowed_hosts)
app.include_router(onboarding_router)
app.include_router(properties_router)
app.include_router(agent_config_router)
app.include_router(customers_router)
app.include_router(calls_router)
app.include_router(telephony_router)
app.include_router(plivo_stream_router)
last_call = -100.0
LOCAL = os.getenv("MYMANE_LOCAL") == "1" and os.getenv("LIVEKIT_URL") == "ws://127.0.0.1:7880"


@app.get("/api/status")
def status():
    mode = config.voice_isolator_mode()
    return {
        "missing": config.missing(),
        "local": LOCAL,
        "provider": config.PROVIDER,
        "model": config.MODEL,
        "ttsProvider": config.tts_provider(),
        "sttProvider": config.stt_provider(),
        "rates": config.rates(),
        "voiceIsolator": {
            "mode": mode,
            "ready": config.voice_isolator_ready(mode=mode),
        },
    }


def check_browser(request: Request):
    if (
        request.headers.get("origin")
        not in {
            "http://127.0.0.1:8000",
            "http://127.0.0.1:5173",
            "http://localhost:8000",
            "http://localhost:5173",
        }
        or request.headers.get("x-trial") != "browser"
    ):
        raise HTTPException(403, "Local playground only")


@app.post("/api/local-test")
async def local_test(request: Request, response: Response):
    check_browser(request)
    if not LOCAL:
        raise HTTPException(404, "Local mode required")
    room = "probe-" + uuid4().hex
    response.headers["Cache-Control"] = "no-store"
    tokens = [
        api.AccessToken()
        .with_identity(identity)
        .with_ttl(timedelta(seconds=60))
        .with_grants(
            api.VideoGrants(
                room_join=True,
                room=room,
                can_publish=True,
                can_publish_sources=["microphone"],
                can_subscribe=True,
                can_publish_data=False,
            )
        )
        .to_jwt()
        for identity in ("probe-a", "probe-b")
    ]
    return {"url": os.environ["LIVEKIT_URL"], "tokens": tokens}


@app.post("/api/join")
async def join(request: Request, response: Response):
    global last_call
    check_browser(request)
    if config.missing():
        raise HTTPException(503, "Configure providers and restart the API.")
    if time.monotonic() - last_call < 4:
        raise HTTPException(429, "Wait four seconds before reconnecting.")
    last_call = time.monotonic()
    room = "trial-" + uuid4().hex
    token = (
        api.AccessToken()
        .with_identity("tester-" + uuid4().hex)
        .with_ttl(timedelta(minutes=2))
        .with_grants(
            api.VideoGrants(
                room_join=True,
                room=room,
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
    response.headers["Cache-Control"] = "no-store"
    return {"url": os.environ["LIVEKIT_URL"], "token": token}


app.mount(
    "/",
    StaticFiles(directory=config.ROOT / "apps/web/dist", html=True, check_dir=False),
    name="web",
)
