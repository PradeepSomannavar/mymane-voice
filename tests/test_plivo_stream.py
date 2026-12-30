"""Unit tests for Plivo Bidirectional <Stream> token signing, Answer XML, and WS auth."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from apps.api.main import app
from apps.api.plivo_stream import create_stream_token, verify_stream_token
from apps.api.telephony import compute_plivo_v3_signature


def test_stream_token_sign_verify_and_expiry():
    tok = create_stream_token(
        call_uuid="call-123",
        caller="+919845012345",
        auth_token="secret-token",
        now_ts=1_700_000_000,
    )
    claims = verify_stream_token(tok, "secret-token", now_ts=1_700_000_010)
    assert claims is not None
    assert claims["call_uuid"] == "call-123"
    assert claims["caller"] == "+919845012345"

    # Tampered token or wrong secret is rejected
    assert verify_stream_token(tok, "wrong-secret", now_ts=1_700_000_010) is None
    assert verify_stream_token(tok + "x", "secret-token", now_ts=1_700_000_010) is None

    # Expired token is rejected
    assert verify_stream_token(tok, "secret-token", now_ts=1_700_000_500) is None


def test_plivo_answer_returns_bidirectional_stream_xml_when_no_sip_domain(monkeypatch):
    auth_token = "plivo-test-secret"
    public_base = "https://demo.ngrok-free.app"
    monkeypatch.setenv("PLIVO_AUTH_TOKEN", auth_token)
    monkeypatch.setenv("PLIVO_PHONE_NUMBER", "+918065538663")
    monkeypatch.setenv("MYMANE_PUBLIC_API_BASE_URL", public_base)
    monkeypatch.setenv("MYMANE_FALLBACK_STAFF_NUMBER", "+919845000000")
    monkeypatch.delenv("LIVEKIT_SIP_DOMAIN", raising=False)

    client = TestClient(app, base_url="http://127.0.0.1:8000")
    params = {"CallUUID": "uuid-abc-1", "From": "+919845011111", "To": "+918065538663"}
    nonce = "nonce-123"
    url = f"{public_base}/api/telephony/plivo/answer"
    sig = compute_plivo_v3_signature("POST", url, nonce, auth_token, params)

    res = client.post(
        "/api/telephony/plivo/answer",
        data=params,
        headers={
            "X-Plivo-Signature-V3": sig,
            "X-Plivo-Signature-V3-Nonce": nonce,
        },
    )
    assert res.status_code == 200
    assert '<Stream bidirectional="true" keepCallAlive="true"' in res.text
    assert 'contentType="audio/x-l16;rate=16000"' in res.text
    assert "wss://demo.ngrok-free.app/api/telephony/plivo/stream?token=" in res.text

    # Failover=1 still routes to staff fallback number
    fail_url = f"{public_base}/api/telephony/plivo/answer?failover=1"
    fail_sig = compute_plivo_v3_signature("POST", fail_url, nonce, auth_token, params)
    fail_res = client.post(
        "/api/telephony/plivo/answer?failover=1",
        data=params,
        headers={
            "X-Plivo-Signature-V3": fail_sig,
            "X-Plivo-Signature-V3-Nonce": nonce,
        },
    )
    assert fail_res.status_code == 200
    assert "<Number>+919845000000</Number>" in fail_res.text


def test_plivo_stream_ws_rejects_invalid_token(monkeypatch):
    monkeypatch.setenv("PLIVO_AUTH_TOKEN", "plivo-test-secret")
    client = TestClient(app, base_url="http://127.0.0.1:8000")
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/api/telephony/plivo/stream?token=bad.token"),
    ):
        pass


def test_end_call_tool_triggers_hangup_sink():
    import asyncio

    from apps.agent.trial import TrialActions

    reasons: list[str] = []
    actions = TrialActions(hangup_sink=reasons.append)
    # Premature 'completed' and 'human_requested' before saving must be rejected
    blocked = asyncio.run(actions.end_call(reason="completed"))
    assert "Cannot end call" in blocked
    blocked_hr = asyncio.run(actions.end_call(reason="human_requested"))
    assert "staff_request" in blocked_hr
    assert reasons == []
    assert actions.ended_reason is None

    # Bogus/unsupported reason (e.g. caller_goodbye on a greeting) must be rejected
    blocked_greet = asyncio.run(actions.end_call(reason="caller_goodbye"))  # type: ignore[arg-type]
    assert "Invalid end_call reason" in blocked_greet
    assert reasons == []
    assert actions.ended_reason is None

    # Confirmed abuse/off-topic can end immediately
    result = asyncio.run(actions.end_call(reason="abuse_confirmed"))
    assert actions.ended_reason == "abuse_confirmed"
    assert reasons == ["abuse_confirmed"]
    assert "Call hangup scheduled" in result


def test_lessor_intake_schedules_hangup_directly_without_second_tool_hop():
    import asyncio

    from apps.agent.trial import TrialActions

    reasons: list[str] = []
    actions = TrialActions(hangup_sink=reasons.append)
    res = asyncio.run(
        actions.lessor_intake(
            "shop", "Shahapur", expected_monthly_inr=25000, raw_expression="25k per month"
        )
    )
    assert "hangup scheduled" in res
    assert actions.ended_reason == "completed"
    assert reasons == ["completed"]
