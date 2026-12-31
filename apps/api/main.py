"""MyMane Voice FastAPI server — telephony webhooks, call analytics, and dashboard API."""

import os
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from apps import config
from apps.api.agent_config import router as agent_config_router
from apps.api.calls import router as calls_router
from apps.api.customers import router as customers_router
from apps.api.onboarding import router as onboarding_router
from apps.api.plivo_stream import router as plivo_stream_router
from apps.api.telephony import router as telephony_router

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
_allowed_hosts = ["127.0.0.1", "localhost", "api"]
_public_host = urlsplit(os.getenv("MYMANE_PUBLIC_API_BASE_URL", "").strip()).hostname
if _public_host and _public_host not in _allowed_hosts:
    _allowed_hosts.append(_public_host)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=_allowed_hosts)
app.include_router(onboarding_router)
app.include_router(agent_config_router)
app.include_router(customers_router)
app.include_router(calls_router)
app.include_router(telephony_router)
app.include_router(plivo_stream_router)


@app.get("/api/status")
def status():
    mode = config.voice_isolator_mode()
    return {
        "missing": config.missing(),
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


app.mount(
    "/",
    StaticFiles(directory=config.ROOT / "apps/web/dist", html=True, check_dir=False),
    name="web",
)
