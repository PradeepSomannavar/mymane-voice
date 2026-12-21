"""Loopback-only M1 playground. Never expose this unauthenticated service publicly."""

import os
import time
from datetime import timedelta
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from livekit import api
from starlette.middleware.trustedhost import TrustedHostMiddleware

from apps import config

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
last_call = -100.0


@app.get("/api/status")
def status():
    return {
        "missing": config.missing(),
        "provider": config.PROVIDER,
        "model": config.MODEL,
        "rates": config.rates(),
    }


@app.post("/api/join")
async def join(request: Request, response: Response):
    global last_call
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
