import base64
import json

import pytest
from fastapi.testclient import TestClient

from apps.agent.main import search, usage
from apps.api import main

client = TestClient(main.app, base_url="http://127.0.0.1:8000")
headers = {"origin": "http://127.0.0.1:8000", "x-trial": "browser"}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(main.config, "PROVIDER", "openai")
    for name in (
        "LIVEKIT_URL",
        "LIVEKIT_API_KEY",
        "LIVEKIT_API_SECRET",
        "SARVAM_API_KEY",
        "OPENAI_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)


def test_missing():
    assert "LIVEKIT_URL" in client.get("/api/status").json()["missing"]
    assert client.post("/api/join", headers=headers).status_code == 503
    assert (
        client.post("/api/join", headers={**headers, "origin": "https://other.example"}).status_code
        == 403
    )


def test_token(monkeypatch):
    for key in main.config.missing():
        monkeypatch.setenv(key, "x" * 40)
    monkeypatch.setattr(main, "last_call", -100)
    res = client.post("/api/join", headers=headers)
    assert res.headers["cache-control"] == "no-store"
    claims = json.loads(base64.urlsafe_b64decode(res.json()["token"].split(".")[1] + "=="))
    grant = claims["video"]
    assert grant["room"].startswith("trial-") and grant["canPublishSources"] == ["microphone"]
    assert claims["roomConfig"]["agents"][0]["agentName"] == main.config.AGENT
    assert "x" * 40 not in client.get("/api/status").text
    assert client.post("/api/join", headers=headers).status_code == 429


def test_lookup():
    assert "17500" in search("Tilakwadi", 2, 18000)
    assert "No active" in search("Tilakwadi", 2, 16000)
    assert "No active" in search("unknown", 2, 18000)
    assert usage([])["audio"] == 0
