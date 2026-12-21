import base64
import json

import pytest
from fastapi.testclient import TestClient

from apps.agent.main import usage
from apps.agent.trial import search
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


def decode_claims(token: str) -> dict:
    return json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))


def test_local_test_gating_and_headers(monkeypatch):
    monkeypatch.setattr(main, "LOCAL", False)
    assert client.post("/api/local-test", headers=headers).status_code == 404
    monkeypatch.setattr(main, "LOCAL", True)
    assert client.post("/api/local-test").status_code == 403
    assert (
        client.post(
            "/api/local-test", headers={**headers, "origin": "https://other.example"}
        ).status_code
        == 403
    )
    assert (
        client.post("/api/local-test", headers={"origin": "http://127.0.0.1:8000"}).status_code
        == 403
    )


def test_local_test_tokens(monkeypatch):
    monkeypatch.setattr(main, "LOCAL", True)
    monkeypatch.setenv("LIVEKIT_URL", "ws://127.0.0.1:7880")
    monkeypatch.setenv("LIVEKIT_API_KEY", "trial-key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "s" * 40)
    res = client.post("/api/local-test", headers=headers)
    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-store"
    body = res.json()
    assert body["url"] == "ws://127.0.0.1:7880"
    assert len(body["tokens"]) == 2
    assert "s" * 40 not in res.text
    claims = [decode_claims(token) for token in body["tokens"]]
    assert {c["sub"] for c in claims} == {"probe-a", "probe-b"}
    rooms = {c["video"]["room"] for c in claims}
    assert len(rooms) == 1
    room = next(iter(rooms))
    assert room.startswith("probe-")
    for c in claims:
        grant = c["video"]
        assert grant["roomJoin"] is True
        assert grant["canPublish"] is True
        assert grant["canPublishSources"] == ["microphone"]
        assert grant["canSubscribe"] is True
        assert grant["canPublishData"] is False
        assert "roomConfig" not in c
        assert c["exp"] - c["nbf"] <= 60


def test_lookup():
    assert "17500" in search("Tilakwadi", 2, 18000)
    assert "No active" in search("Tilakwadi", 2, 16000)
    assert "No active" in search("unknown", 2, 18000)
    assert usage([])["audio"] == 0
