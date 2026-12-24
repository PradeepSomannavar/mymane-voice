"""Tests for Plivo India signed webhooks, SIP Answer/Failover XML, 4590 detection, and LiveKit SIP setup."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from apps import config
from apps.api.main import app
from apps.api.onboarding import get_db
from apps.api.telephony import _SEEN_EVENTS, compute_plivo_v3_signature
from packages.database.models import Base
from scripts.plivo_sip_setup import (
    ROOM_PREFIX,
    TRUNK_NAME,
    build_dispatch_rule_request,
    build_inbound_trunk_request,
)


@pytest.fixture()
def plivo_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    _SEEN_EVENTS.clear()
    monkeypatch.setenv("PLIVO_AUTH_ID", "MA_SYNTHETIC_TEST_ID")
    monkeypatch.setenv("PLIVO_AUTH_TOKEN", "synthetic_test_plivo_token_value")
    monkeypatch.setenv("PLIVO_PHONE_NUMBER", "+918000000001")
    monkeypatch.setenv("PLIVO_SIP_ALLOWED_IPS", "1.2.3.4/32,5.6.7.8/32")
    monkeypatch.setenv("LIVEKIT_SIP_DOMAIN", "sip.example.in")
    monkeypatch.setenv("MYMANE_FALLBACK_STAFF_NUMBER", "+919845000000")
    monkeypatch.delenv("MYMANE_PUBLIC_API_BASE_URL", raising=False)

    db_file = tmp_path / "plivo_test.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def _db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    try:
        yield client
    finally:
        app.dependency_overrides.clear()
        _SEEN_EVENTS.clear()


def _signed_headers(
    url: str, params: dict[str, str], token: str = "synthetic_test_plivo_token_value"
):
    nonce = "nonce-123456"
    sig = compute_plivo_v3_signature("POST", url, nonce, token, params)
    return {
        "X-Plivo-Signature-V3": sig,
        "X-Plivo-Signature-V3-Nonce": nonce,
    }


def test_plivo_answer_requires_valid_v3_signature_and_routes_to_selfhosted_sip(
    plivo_env: TestClient,
):
    url = "http://127.0.0.1:8000/api/telephony/plivo/answer"
    params = {"From": "+919845011111", "To": "+918000000001", "CallUUID": "uuid-001"}

    # Missing signature rejected.
    assert plivo_env.post("/api/telephony/plivo/answer", data=params).status_code == 403

    # Wrong token signature rejected.
    bad_headers = _signed_headers(url, params, token="wrong_token")
    assert (
        plivo_env.post("/api/telephony/plivo/answer", data=params, headers=bad_headers).status_code
        == 403
    )

    # Valid V3 signature returns SIP routing XML + staff fallback.
    ok_headers = _signed_headers(url, params)
    res = plivo_env.post("/api/telephony/plivo/answer", data=params, headers=ok_headers)
    assert res.status_code == 200
    assert "application/xml" in res.headers["content-type"]
    assert "<User>sip:918000000001@sip.example.in;transport=udp</User>" in res.text
    assert "<Number>+919845000000</Number>" in res.text

    # Explicit failover=1 skips SIP and dials manual staff fallback directly.
    fail_url = f"{url}?failover=1"
    fail_headers = _signed_headers(fail_url, params)
    fail_res = plivo_env.post(
        "/api/telephony/plivo/answer?failover=1", data=params, headers=fail_headers
    )
    assert fail_res.status_code == 200
    assert "<User>" not in fail_res.text
    assert "<Number>+919845000000</Number>" in fail_res.text


def test_plivo_events_deduplicates_and_flags_4590_media_anchoring_error(plivo_env: TestClient):
    url = "http://127.0.0.1:8000/api/telephony/plivo/events"
    params = {
        "CallUUID": "uuid-4590",
        "Event": "Hangup",
        "CallStatus": "failed",
        "HangupCauseCode": "4590",
        "HangupCause": "MEDIA_ANCHORING_ERROR",
    }
    headers = _signed_headers(url, params)

    first = plivo_env.post("/api/telephony/plivo/events", data=params, headers=headers)
    assert first.status_code == 200
    body = first.json()
    assert body["accepted"] is True
    assert body["duplicate"] is False
    assert body["mediaAnchoringViolation"] is True

    # Replaying the exact same event is deduplicated cleanly.
    second = plivo_env.post("/api/telephony/plivo/events", data=params, headers=headers)
    assert second.status_code == 200
    assert second.json()["duplicate"] is True


def test_telephony_status_requires_auth_and_redacts_secrets(plivo_env: TestClient):
    assert plivo_env.get("/api/telephony/status").status_code == 401

    owner_tok = plivo_env.post(
        "/api/onboarding/bootstrap",
        json={
            "email": "owner@mymane.in",
            "full_name": "Owner",
            "password": "OwnerPassword!123",
        },
    ).json()["sessionToken"]

    res = plivo_env.get("/api/telephony/status", headers={"Authorization": f"Bearer {owner_tok}"})
    assert res.status_code == 200
    data = res.json()
    assert data["ready"] is True
    assert data["provider"] == "plivo_india_selfhosted_sip"
    assert data["allowedIpCount"] == 2
    assert data["fallbackStaffConfigured"] is True
    # Secrets must never appear anywhere in the status payload.
    assert "synthetic_test_plivo_token_value" not in res.text
    assert "MA_SYNTHETIC_TEST_ID" not in res.text


def test_livekit_sip_trunk_and_dispatch_rule_builders():
    trunk_req = build_inbound_trunk_request("+918000000001", ["1.2.3.4/32", "5.6.7.8/32"])
    assert trunk_req.trunk.name == TRUNK_NAME
    assert list(trunk_req.trunk.numbers) == ["+918000000001"]
    assert list(trunk_req.trunk.allowed_addresses) == ["1.2.3.4/32", "5.6.7.8/32"]

    rule_req = build_dispatch_rule_request(["ST_123"])
    assert list(rule_req.trunk_ids) == ["ST_123"]
    assert rule_req.rule.dispatch_rule_individual.room_prefix == ROOM_PREFIX
    assert rule_req.room_config.agents[0].agent_name == config.AGENT
