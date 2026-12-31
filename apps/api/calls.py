"""M2 Deliverable 5: Call history, private recording playback RBAC, analysis, and 90-day expiry."""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from apps import config
from apps.api.onboarding import (
    RECORDING_PLAYBACK_ROLES,
    AdminEmployee,
    CurrentEmployee,
    DbDep,
    NowDep,
    _as_utc,
    _record_audit,
)
from packages.database.models import (
    CallRecord,
    CustomerProfile,
    Employee,
    PropertyLead,
    RecordingAsset,
    StaffTask,
)

DEFAULT_RETENTION_DAYS = 90
PLAYBACK_GRANT_TTL_SECONDS = 300
# Short-lived playback grants issued by POST /api/calls/{call_id}/recording/playback.
# Maps grant_token -> (call_id, expires_at_utc).
_PLAYBACK_GRANTS: dict[str, tuple[str, datetime]] = {}


def _resolve_recording_file(storage_key: str) -> Path | None:
    if not storage_key:
        return None
    root = config.recordings_dir().resolve()
    candidate = (root / Path(storage_key).name).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


CallDirection = Literal["inbound", "outbound", "browser_trial"]
LanguageCode = Literal["kn", "en", "hi", "mr"]
SpeakerRole = Literal["caller", "agent", "staff"]
TransferOutcome = Literal[
    "none",
    "transferred",
    "callback_scheduled",
    "busy_fallback",
    "failed",
]
CaptureStatus = Literal["captured", "missing", "failed"]
ConsentStatus = Literal["recorded", "opted_out", "unknown"]
IngestionStatus = Literal["pending", "verified", "failed"]

# Conservative INR defaults when INR_* env vars are not set.
DEFAULT_RATES_INR: dict[str, float] = {
    "ROOM_MIN": 0.45,
    "STT_MIN": 0.60,
    "TTS_1K": 1.20,
    "INPUT_1M": 25.0,
    "OUTPUT_1M": 75.0,
}


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SpeakerTurn(StrictModel):
    speaker: SpeakerRole
    language: LanguageCode = "kn"
    text: str = Field(min_length=1, max_length=4000)
    timestamp_sec: float = Field(default=0.0, ge=0.0)


class UsageBreakdown(StrictModel):
    stt_seconds: float = Field(default=0.0, ge=0.0)
    tts_chars: int = Field(default=0, ge=0)
    llm_input_tokens: int = Field(default=0, ge=0)
    llm_output_tokens: int = Field(default=0, ge=0)


class RecordingInput(StrictModel):
    storage_key: str = Field(min_length=3, max_length=255)
    content_type: str = Field(default="audio/ogg", min_length=3, max_length=64)
    duration_seconds: int = Field(default=0, ge=0)
    size_bytes: int = Field(default=0, ge=0)
    capture_status: CaptureStatus = "captured"
    consent_status: ConsentStatus = "recorded"
    ingestion_status: IngestionStatus = "verified"
    retention_days: int = Field(default=DEFAULT_RETENTION_DAYS, ge=1, le=365)


class CallRecordCreate(StrictModel):
    room_name: str = Field(min_length=2, max_length=120)
    direction: CallDirection = "inbound"
    primary_language: LanguageCode = "kn"
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_seconds: int = Field(default=0, ge=0)
    turns: list[SpeakerTurn] = Field(default_factory=list)
    english_summary: str = Field(default="", max_length=4000)
    matched_property_ids: list[str] = Field(default_factory=list)
    transfer_outcome: TransferOutcome = "none"
    usage: UsageBreakdown = Field(default_factory=UsageBreakdown)
    estimated_cost_inr: float | None = Field(default=None, ge=0.0)
    customer_id: str | None = None
    lead_id: str | None = None
    task_id: str | None = None
    handled_by_employee_id: str | None = None
    recording: RecordingInput | None = None


def _estimate_cost_inr(duration_seconds: int, usage: UsageBreakdown) -> float:
    rates = config.rates() or DEFAULT_RATES_INR
    room_cost = (duration_seconds / 60.0) * rates["ROOM_MIN"]
    stt_cost = (usage.stt_seconds / 60.0) * rates["STT_MIN"]
    tts_cost = (usage.tts_chars / 1000.0) * rates["TTS_1K"]
    in_cost = (usage.llm_input_tokens / 1_000_000.0) * rates["INPUT_1M"]
    out_cost = (usage.llm_output_tokens / 1_000_000.0) * rates["OUTPUT_1M"]
    return round(room_cost + stt_cost + tts_cost + in_cost + out_cost, 4)


def _recording_view(rec: RecordingAsset | None, now: datetime) -> dict[str, Any] | None:
    if rec is None:
        return None
    expires_at = _as_utc(rec.expires_at)
    purged = rec.deleted_at is not None
    expired = purged or expires_at <= now
    return {
        "id": rec.id,
        "contentType": rec.content_type,
        "durationSeconds": rec.duration_seconds,
        "sizeBytes": rec.size_bytes,
        "captureStatus": rec.capture_status,
        "consentStatus": rec.consent_status,
        "ingestionStatus": rec.ingestion_status,
        "retentionDays": rec.retention_days,
        "expiresAt": expires_at.isoformat(),
        "deletedAt": _as_utc(rec.deleted_at).isoformat() if rec.deleted_at else None,
        "expired": expired,
        "playable": (
            not expired
            and rec.capture_status == "captured"
            and rec.ingestion_status == "verified"
            and bool(rec.storage_key)
        ),
    }


def _call_summary_view(call: CallRecord, now: datetime) -> dict[str, Any]:
    turns = json.loads(call.turns_json)
    usage_data = json.loads(call.usage_json) if call.usage_json else {}
    extracted = usage_data.get("extracted") if isinstance(usage_data, dict) else None
    caller_phone = usage_data.get("caller_phone") if isinstance(usage_data, dict) else None
    return {
        "id": call.id,
        "roomName": call.room_name,
        "direction": call.direction,
        "primaryLanguage": call.primary_language,
        "startedAt": _as_utc(call.started_at).isoformat(),
        "endedAt": _as_utc(call.ended_at).isoformat(),
        "durationSeconds": call.duration_seconds,
        "turnCount": len(turns),
        "englishSummary": call.english_summary,
        "matchedPropertyIds": json.loads(call.matched_property_ids_json),
        "transferOutcome": call.transfer_outcome,
        "estimatedCostInr": round(call.estimated_cost_inr, 4),
        "customerId": call.customer_id,
        "leadId": call.lead_id,
        "taskId": call.task_id,
        "handledByEmployeeId": call.handled_by_employee_id,
        "callerPhone": caller_phone,
        "extracted": extracted if isinstance(extracted, dict) else None,
        "recording": _recording_view(call.recording, now),
    }


def _call_detail_view(db: DbDep, call: CallRecord, now: datetime) -> dict[str, Any]:
    base = _call_summary_view(call, now)
    base["turns"] = json.loads(call.turns_json)
    base["usage"] = json.loads(call.usage_json)

    lead_view: dict[str, Any] | None = None
    if call.lead_id:
        lead = db.get(PropertyLead, call.lead_id)
        if lead is not None:
            lead_view = {
                "id": lead.id,
                "intent": lead.intent,
                "propertyType": lead.property_type,
                "locality": lead.locality,
                "amountInr": lead.amount_inr,
                "bedrooms": lead.bedrooms,
                "status": lead.status,
                "assignedEmployeeId": lead.assigned_employee_id,
            }

    customer_view: dict[str, Any] | None = None
    if call.customer_id:
        cust = db.get(CustomerProfile, call.customer_id)
        if cust is not None and cust.deleted_at is None:
            customer_view = {
                "id": cust.id,
                "displayName": cust.display_name,
                "phoneMasked": f"••••{cust.phone_last4}",
                "preferredLanguage": cust.preferred_language,
                "ownerEmployeeId": cust.owner_employee_id,
            }

    task_view: dict[str, Any] | None = None
    if call.task_id:
        task = db.get(StaffTask, call.task_id)
        if task is not None:
            task_view = {
                "id": task.id,
                "kind": task.kind,
                "status": task.status,
                "assignedEmployeeId": task.assigned_employee_id,
                "summary": task.summary,
            }

    handler_view: dict[str, Any] | None = None
    if call.handled_by_employee_id:
        emp = db.get(Employee, call.handled_by_employee_id)
        if emp is not None:
            handler_view = {
                "id": emp.id,
                "fullName": emp.full_name,
                "role": emp.role,
                "status": emp.status,
            }

    base["lead"] = lead_view
    base["customer"] = customer_view
    base["task"] = task_view
    base["handledBy"] = handler_view
    return base


router = APIRouter(tags=["calls"])


@router.post("/api/calls", status_code=201)
def create_call_record(
    body: CallRecordCreate,
    employee: CurrentEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    existing = db.scalar(select(CallRecord).where(CallRecord.room_name == body.room_name))
    if existing is not None:
        raise HTTPException(409, "A call record for this room already exists.")

    if body.customer_id and db.get(CustomerProfile, body.customer_id) is None:
        raise HTTPException(404, "Customer not found.")
    if body.lead_id and db.get(PropertyLead, body.lead_id) is None:
        raise HTTPException(404, "Lead not found.")
    if body.task_id and db.get(StaffTask, body.task_id) is None:
        raise HTTPException(404, "Task not found.")
    if body.handled_by_employee_id and db.get(Employee, body.handled_by_employee_id) is None:
        raise HTTPException(404, "Handling employee not found.")

    ended_at = _as_utc(body.ended_at) if body.ended_at else now
    started_at = (
        _as_utc(body.started_at)
        if body.started_at
        else ended_at - timedelta(seconds=body.duration_seconds)
    )
    if ended_at < started_at:
        raise HTTPException(422, "Call end time cannot precede start time.")

    duration = (
        body.duration_seconds
        if body.duration_seconds > 0
        else int((ended_at - started_at).total_seconds())
    )
    estimated_cost = (
        round(body.estimated_cost_inr, 4)
        if body.estimated_cost_inr is not None
        else _estimate_cost_inr(duration, body.usage)
    )

    call = CallRecord(
        room_name=body.room_name,
        direction=body.direction,
        primary_language=body.primary_language,
        started_at=started_at,
        ended_at=ended_at,
        duration_seconds=duration,
        turns_json=json.dumps([t.model_dump() for t in body.turns], ensure_ascii=False),
        english_summary=body.english_summary,
        matched_property_ids_json=json.dumps(body.matched_property_ids, ensure_ascii=False),
        transfer_outcome=body.transfer_outcome,
        usage_json=json.dumps(body.usage.model_dump(), ensure_ascii=False),
        estimated_cost_inr=estimated_cost,
        customer_id=body.customer_id,
        lead_id=body.lead_id,
        task_id=body.task_id,
        handled_by_employee_id=body.handled_by_employee_id,
        created_at=now,
    )
    db.add(call)
    db.flush()

    if body.recording is not None:
        rec = RecordingAsset(
            call_id=call.id,
            storage_key=body.recording.storage_key,
            content_type=body.recording.content_type,
            duration_seconds=body.recording.duration_seconds or duration,
            size_bytes=body.recording.size_bytes,
            capture_status=body.recording.capture_status,
            consent_status=body.recording.consent_status,
            ingestion_status=body.recording.ingestion_status,
            retention_days=body.recording.retention_days,
            expires_at=ended_at + timedelta(days=body.recording.retention_days),
            created_at=now,
        )
        db.add(rec)
        db.flush()
        db.refresh(call)

    _record_audit(
        db,
        "call.recorded",
        actor_id=employee.id,
        detail={
            "callId": call.id,
            "roomName": call.room_name,
            "transferOutcome": call.transfer_outcome,
            "hasRecording": body.recording is not None,
        },
    )
    db.commit()
    return {"call": _call_detail_view(db, call, now)}


@router.get("/api/calls")
def list_call_records(
    employee: CurrentEmployee,
    db: DbDep,
    now: NowDep,
    transfer_outcome: TransferOutcome | None = None,
    language: LanguageCode | None = None,
    limit: int = Query(default=50, ge=1, le=500),
) -> dict[str, Any]:
    _ = employee
    stmt = select(CallRecord).order_by(CallRecord.started_at.desc()).limit(limit)
    if transfer_outcome is not None:
        stmt = stmt.where(CallRecord.transfer_outcome == transfer_outcome)
    if language is not None:
        stmt = stmt.where(CallRecord.primary_language == language)
    rows = db.scalars(stmt).all()

    lead_ids = {r.lead_id for r in rows if r.lead_id}
    cust_ids = {r.customer_id for r in rows if r.customer_id}
    leads_map = (
        {
            lead.id: lead
            for lead in db.scalars(select(PropertyLead).where(PropertyLead.id.in_(lead_ids))).all()
        }
        if lead_ids
        else {}
    )
    cust_map = (
        {
            cust.id: cust
            for cust in db.scalars(
                select(CustomerProfile).where(CustomerProfile.id.in_(cust_ids))
            ).all()
        }
        if cust_ids
        else {}
    )

    items = []
    for r in rows:
        item = _call_summary_view(r, now)
        lead = leads_map.get(r.lead_id) if r.lead_id else None
        cust = cust_map.get(r.customer_id) if r.customer_id else None
        item["lead"] = (
            {
                "id": lead.id,
                "intent": lead.intent,
                "propertyType": lead.property_type,
                "locality": lead.locality,
                "amountInr": lead.amount_inr,
                "bedrooms": lead.bedrooms,
                "rawExpression": lead.raw_expression,
                "status": lead.status,
            }
            if lead is not None
            else None
        )
        item["customer"] = (
            {
                "id": cust.id,
                "displayName": cust.display_name,
                "phoneMasked": f"••••{cust.phone_last4}",
            }
            if cust is not None and cust.deleted_at is None
            else None
        )
        items.append(item)
    return {"calls": items}


@router.get("/api/calls/{call_id}")
def get_call_record(
    call_id: str,
    employee: CurrentEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    _ = employee
    call = db.get(CallRecord, call_id)
    if call is None:
        raise HTTPException(404, "Call record not found.")
    return {"call": _call_detail_view(db, call, now)}


@router.post("/api/calls/{call_id}/recording/playback")
def authorize_recording_playback(
    call_id: str,
    response: Response,
    employee: CurrentEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    """Issue a short-lived private playback grant after RBAC and 90-day retention checks."""
    if employee.role not in RECORDING_PLAYBACK_ROLES:
        _record_audit(
            db,
            "recording.playback_denied",
            actor_id=employee.id,
            detail={"callId": call_id, "role": employee.role},
        )
        db.commit()
        raise HTTPException(403, "Your role does not permit recording playback.")

    call = db.get(CallRecord, call_id)
    if call is None or call.recording is None:
        raise HTTPException(404, "Recording not found for this call.")

    rec = call.recording
    if rec.deleted_at is not None or _as_utc(rec.expires_at) <= now or not rec.storage_key:
        _record_audit(
            db,
            "recording.playback_expired",
            actor_id=employee.id,
            detail={"callId": call_id, "recordingId": rec.id},
        )
        db.commit()
        raise HTTPException(410, "Call recording has expired and is no longer available.")

    if rec.capture_status != "captured" or rec.ingestion_status != "verified":
        raise HTTPException(409, "Call recording is not ready for playback.")

    grant_expires = now + timedelta(seconds=PLAYBACK_GRANT_TTL_SECONDS)
    grant_token = secrets.token_urlsafe(24)
    # Prune expired tokens before adding a new grant.
    expired_keys = [k for k, (_, exp) in _PLAYBACK_GRANTS.items() if exp <= now]
    for k in expired_keys:
        _PLAYBACK_GRANTS.pop(k, None)
    _PLAYBACK_GRANTS[grant_token] = (call.id, grant_expires)
    _record_audit(
        db,
        "recording.playback_granted",
        actor_id=employee.id,
        detail={"callId": call_id, "recordingId": rec.id, "role": employee.role},
    )
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {
        "callId": call.id,
        "recordingId": rec.id,
        "authorized": True,
        "grantToken": grant_token,
        "streamUrl": f"/api/calls/{call.id}/recording/stream?grant={grant_token}",
        "expiresAt": grant_expires.isoformat(),
        "contentType": rec.content_type,
        "durationSeconds": rec.duration_seconds,
    }


@router.get("/api/calls/{call_id}/recording/stream")
def stream_call_recording(
    call_id: str,
    db: DbDep,
    now: NowDep,
    grant: str = Query(min_length=8),
) -> FileResponse:
    """Stream a private call recording using a short-lived RBAC playback grant."""
    entry = _PLAYBACK_GRANTS.get(grant)
    if entry is None:
        raise HTTPException(403, "Invalid or expired playback grant.")
    granted_call_id, expires_at = entry
    if granted_call_id != call_id or expires_at <= now:
        _PLAYBACK_GRANTS.pop(grant, None)
        raise HTTPException(403, "Invalid or expired playback grant.")

    call = db.get(CallRecord, call_id)
    if call is None or call.recording is None:
        raise HTTPException(404, "Recording not found for this call.")

    rec = call.recording
    if rec.deleted_at is not None or _as_utc(rec.expires_at) <= now or not rec.storage_key:
        raise HTTPException(410, "Call recording has expired and is no longer available.")

    file_path = _resolve_recording_file(rec.storage_key)
    if file_path is None:
        raise HTTPException(404, "Recording audio file is not available on disk.")

    return FileResponse(
        path=file_path,
        media_type=rec.content_type,
        filename=file_path.name,
        headers={"Cache-Control": "no-store"},
    )


class RecordingDeleteRequest(StrictModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, populate_by_name=True)

    call_ids: list[str] = Field(default_factory=list, alias="callIds")
    older_than_days: int | None = Field(default=None, ge=0, le=3650, alias="olderThanDays")
    last_days: int | None = Field(default=None, ge=1, le=3650, alias="lastDays")


@router.post("/api/recordings/delete")
def delete_recordings(
    body: RecordingDeleteRequest,
    admin: AdminEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    """Manually delete selected or date-filtered audio recordings while keeping transcripts & analytics."""
    if not body.call_ids and body.older_than_days is None and body.last_days is None:
        raise HTTPException(
            400, "Specify callIds, olderThanDays, or lastDays to delete recordings."
        )

    stmt = (
        select(RecordingAsset, CallRecord)
        .join(CallRecord, RecordingAsset.call_id == CallRecord.id)
        .where(RecordingAsset.deleted_at.is_(None))
    )
    if body.call_ids:
        stmt = stmt.where(RecordingAsset.call_id.in_(body.call_ids))

    rows = db.execute(stmt).all()
    deleted_call_ids: list[str] = []
    freed_bytes = 0
    for rec, call in rows:
        started = _as_utc(call.started_at)
        if body.older_than_days is not None:
            cutoff = now - timedelta(days=body.older_than_days)
            if started > cutoff:
                continue
        if body.last_days is not None:
            cutoff = now - timedelta(days=body.last_days)
            if started < cutoff:
                continue
        file_path = _resolve_recording_file(rec.storage_key)
        disk_bytes = 0
        if file_path is not None:
            try:
                disk_bytes = file_path.stat().st_size
            except OSError:
                disk_bytes = 0
            file_path.unlink(missing_ok=True)
        freed_bytes += disk_bytes or int(rec.size_bytes or 0)
        rec.deleted_at = now
        rec.storage_key = ""
        deleted_call_ids.append(rec.call_id)
        _record_audit(
            db,
            "recording.manual_deleted",
            actor_id=admin.id,
            detail={
                "callId": rec.call_id,
                "recordingId": rec.id,
                "freedBytes": disk_bytes or int(rec.size_bytes or 0),
                "deletedAt": now.isoformat(),
            },
        )
    db.commit()
    return {
        "deletedCount": len(deleted_call_ids),
        "freedBytes": freed_bytes,
        "deletedCallIds": deleted_call_ids,
    }


@router.post("/api/recordings/expire")
def expire_recordings(
    admin: AdminEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    """Purge recordings past their 90-day retention deadline using the server/simulated clock."""
    candidates = db.scalars(select(RecordingAsset).where(RecordingAsset.deleted_at.is_(None))).all()
    purged_ids: list[str] = []
    for rec in candidates:
        if _as_utc(rec.expires_at) <= now:
            file_path = _resolve_recording_file(rec.storage_key)
            if file_path is not None:
                file_path.unlink(missing_ok=True)
            rec.deleted_at = now
            rec.storage_key = ""
            purged_ids.append(rec.id)
            _record_audit(
                db,
                "recording.expired_purged",
                actor_id=admin.id,
                detail={
                    "callId": rec.call_id,
                    "recordingId": rec.id,
                    "expiredAt": _as_utc(rec.expires_at).isoformat(),
                    "purgedAt": now.isoformat(),
                },
            )
    db.commit()
    return {
        "purgedCount": len(purged_ids),
        "purgedRecordingIds": purged_ids,
        "evaluatedAt": now.isoformat(),
    }
