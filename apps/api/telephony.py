"""Plivo India signed webhook intake, SIP Answer/Failover XML, and redacted readiness status."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.sax.saxutils import escape as xml_escape

from fastapi import APIRouter, HTTPException, Query, Request, Response

from apps import config
from apps.api.onboarding import CurrentEmployee
from apps.api.plivo_stream import create_stream_token

router = APIRouter(tags=["telephony"])

# Bounded in-memory deduplication set for webhook replays within a process lifetime.
_SEEN_EVENTS: set[str] = set()
_MAX_SEEN_EVENTS = 5000


def compute_plivo_v3_signature(
    method: str,
    url: str,
    nonce: str,
    auth_token: str,
    post_params: dict[str, str] | None = None,
) -> str:
    """Compute Plivo Signature V3 (HMAC-SHA256 base64) per Plivo webhook specification."""
    parts = urlsplit(url)
    sorted_qs = urlencode(sorted(parse_qsl(parts.query, keep_blank_values=True)))
    base = urlunsplit((parts.scheme, parts.netloc, parts.path, sorted_qs, ""))
    if method.upper() == "POST" and post_params:
        body_concat = "".join(f"{k}{post_params[k]}" for k in sorted(post_params))
        sep = "." if sorted_qs else "?"
        payload = f"{base}{sep}{body_concat}.{nonce}"
    else:
        payload = f"{base}.{nonce}"
    digest = hmac.new(auth_token.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).digest()
    return base64.b64encode(digest).decode("ascii")


def verify_plivo_v3_signature(
    method: str,
    url: str,
    nonce: str,
    signature_header: str,
    auth_token: str,
    post_params: dict[str, str] | None = None,
) -> bool:
    if not auth_token or not nonce or not signature_header:
        return False
    expected = compute_plivo_v3_signature(method, url, nonce, auth_token, post_params)
    candidates = [s.strip() for s in signature_header.split(",") if s.strip()]
    return any(hmac.compare_digest(expected, cand) for cand in candidates)


def _public_request_url(request: Request) -> str:
    public_base = os.getenv("MYMANE_PUBLIC_API_BASE_URL", "").strip().rstrip("/")
    if public_base:
        qs = f"?{request.url.query}" if request.url.query else ""
        return f"{public_base}{request.url.path}{qs}"
    return str(request.url)


async def _parse_and_verify_plivo(request: Request) -> dict[str, str]:
    auth_token = os.getenv("PLIVO_AUTH_TOKEN", "").strip()
    if not auth_token:
        raise HTTPException(503, "Plivo telephony is not configured on this server.")
    sig = request.headers.get("x-plivo-signature-v3", "")
    nonce = request.headers.get("x-plivo-signature-v3-nonce", "")
    form = await request.form()
    params = {str(k): str(v) for k, v in form.items()}
    url = _public_request_url(request)
    if not verify_plivo_v3_signature(request.method, url, nonce, sig, auth_token, params):
        raise HTTPException(403, "Invalid Plivo webhook signature.")
    return params


def _digits_only(phone: str) -> str:
    return re.sub(r"[^0-9+]", "", phone or "")


def build_answer_xml(
    *,
    to_number: str,
    caller_id: str,
    sip_domain: str,
    fallback_staff_number: str,
    events_url: str,
    stream_ws_url: str = "",
    failover: bool = False,
) -> str:
    """Build Plivo XML routing inbound India calls to LiveKit SIP, Bidirectional Stream, or staff fallback."""
    safe_caller = xml_escape(_digits_only(caller_id) or "unknown")
    safe_fallback = xml_escape(_digits_only(fallback_staff_number))

    if failover or (not sip_domain and not stream_ws_url):
        if safe_fallback:
            return (
                '<?xml version="1.0" encoding="UTF-8"?>'
                "<Response>"
                f'<Dial callerId="{safe_caller}" timeout="30">'
                f"<Number>{safe_fallback}</Number>"
                "</Dial>"
                "</Response>"
            )
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response>"
            "<Speak>Thank you for calling MyMane. Our team is currently busy and will call you back shortly.</Speak>"
            "</Response>"
        )

    if stream_ws_url and not sip_domain:
        status_attr = (
            f' statusCallbackUrl="{xml_escape(events_url)}" statusCallbackMethod="POST"'
            if events_url
            else ""
        )
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            "<Response>"
            '<Stream bidirectional="true" keepCallAlive="true"'
            f' contentType="audio/x-l16;rate=16000"{status_attr}>'
            f"{xml_escape(stream_ws_url)}"
            "</Stream>"
            "</Response>"
        )

    target_user = xml_escape(re.sub(r"[^0-9]", "", to_number) or "mymane")
    safe_domain = xml_escape(sip_domain.strip())
    action_attr = f' action="{xml_escape(events_url)}" method="POST"' if events_url else ""
    fallback_xml = (
        f'<Dial callerId="{safe_caller}" timeout="30"><Number>{safe_fallback}</Number></Dial>'
        if safe_fallback
        else ""
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f'<Dial callerId="{safe_caller}" timeout="20"{action_attr}>'
        f"<User>sip:{target_user}@{safe_domain};transport=udp</User>"
        "</Dial>"
        f"{fallback_xml}"
        "</Response>"
    )


@router.get("/api/telephony/status")
def telephony_status(employee: CurrentEmployee) -> dict[str, Any]:
    """Return redacted Plivo + self-hosted LiveKit SIP readiness (never returns secrets)."""
    _ = employee
    missing = config.plivo_missing()
    return {
        "provider": "plivo_india_selfhosted_sip",
        "ready": len(missing) == 0,
        "missing": missing,
        "sipDomainConfigured": bool(os.getenv("LIVEKIT_SIP_DOMAIN", "").strip()),
        "allowedIpCount": len(config.plivo_allowed_ips()),
        "fallbackStaffConfigured": bool(os.getenv("MYMANE_FALLBACK_STAFF_NUMBER", "").strip()),
    }


@router.post("/api/telephony/plivo/answer")
async def plivo_answer(
    request: Request,
    failover: int = Query(default=0),
) -> Response:
    """Signature-verified Plivo Answer URL returning SIP routing or staff failover XML."""
    params = await _parse_and_verify_plivo(request)
    to_number = params.get("To") or os.getenv("PLIVO_PHONE_NUMBER", "")
    caller_id = params.get("From") or os.getenv("PLIVO_PHONE_NUMBER", "")
    sip_domain = os.getenv("LIVEKIT_SIP_DOMAIN", "").strip()
    fallback_staff = os.getenv("MYMANE_FALLBACK_STAFF_NUMBER", "").strip()
    public_base = os.getenv("MYMANE_PUBLIC_API_BASE_URL", "").strip().rstrip("/")
    events_url = f"{public_base}/api/telephony/plivo/events" if public_base else ""
    stream_ws_url = ""
    if not sip_domain and public_base and not failover:
        ws_base = re.sub(r"^http", "ws", public_base, count=1, flags=re.IGNORECASE)
        auth_token = os.getenv("PLIVO_AUTH_TOKEN", "").strip()
        call_uuid = params.get("CallUUID") or params.get("RequestUUID") or ""
        token = create_stream_token(call_uuid=call_uuid, caller=caller_id, auth_token=auth_token)
        stream_ws_url = f"{ws_base}/api/telephony/plivo/stream?token={token}"

    xml = build_answer_xml(
        to_number=to_number,
        caller_id=caller_id,
        sip_domain=sip_domain,
        fallback_staff_number=fallback_staff,
        events_url=events_url,
        stream_ws_url=stream_ws_url,
        failover=bool(failover),
    )
    return Response(content=xml, media_type="application/xml")


@router.post("/api/telephony/plivo/events")
async def plivo_events(request: Request) -> dict[str, Any]:
    """Signature-verified, idempotent Plivo call status & hangup event intake."""
    params = await _parse_and_verify_plivo(request)
    call_uuid = params.get("CallUUID", "").strip()
    event_name = params.get("Event", "").strip()
    call_status = params.get("CallStatus", "").strip()
    hangup_code = params.get("HangupCauseCode", "").strip()
    hangup_cause = params.get("HangupCause", "").strip()

    dedup_key = f"{call_uuid}:{event_name}:{call_status}:{hangup_code}"
    duplicate = dedup_key in _SEEN_EVENTS if call_uuid else False
    if call_uuid and not duplicate:
        if len(_SEEN_EVENTS) >= _MAX_SEEN_EVENTS:
            _SEEN_EVENTS.clear()
        _SEEN_EVENTS.add(dedup_key)

    # Plivo code 4590 indicates an India media-anchoring violation (docs/india-trial.md).
    media_violation = hangup_code == "4590" or "4590" in hangup_cause
    return {
        "accepted": True,
        "duplicate": duplicate,
        "callUuid": call_uuid,
        "event": event_name or call_status or "unknown",
        "hangupCode": hangup_code or None,
        "mediaAnchoringViolation": media_violation,
    }
