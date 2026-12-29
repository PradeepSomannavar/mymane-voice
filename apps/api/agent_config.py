"""M2 Deliverable 3: Versioned PostgreSQL AI configuration, rollback, and captured leads APIs."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from apps import config as app_config
from apps.api.onboarding import (
    AdminEmployee,
    CurrentEmployee,
    DbDep,
    NowDep,
    _as_utc,
    _record_audit,
)
from packages.database.models import AgentConfig, PropertyLead

FallbackLang = Literal["kn", "en", "hi", "mr"]
VoiceModel = Literal[
    "bulbul:v3",
    "bulbul:v4-flash",
    "eleven_v3_conversational",
    "eleven_v4",
    "eleven_v4_turbo",
    "eleven_v3",
    "eleven_flash_v2_5",
    "eleven_multilingual_v2",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AgentConfigPublish(StrictModel):
    greeting: str = Field(min_length=1, max_length=1200)
    fallback_language: FallbackLang = "kn"
    office_volume: float = Field(default=0.18, ge=0.0, le=1.0)
    voice_model: VoiceModel = "bulbul:v4-flash"
    voice_speaker: str = Field(default="chaitra_kn_conversation", min_length=1, max_length=80)
    voice_pace: float = Field(default=1.05, ge=0.5, le=2.0)
    kannada_style: str = Field(default="", max_length=4000)
    personality: str = Field(min_length=1, max_length=4000)
    rules: str = Field(min_length=1, max_length=4000)


def _default_config_dict() -> dict[str, Any]:
    path = app_config.ROOT / "apps" / "agent" / "ananya.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    voice = raw["voice"]
    use_eleven = app_config.tts_provider() == "elevenlabs"
    return {
        "id": None,
        "version": 0,
        "active": True,
        "source": "default_profile",
        "greeting": raw["greeting"],
        "fallbackLanguage": raw["fallback_language"],
        "officeVolume": raw["office_volume"],
        "voiceModel": app_config.elevenlabs_tts_model() if use_eleven else voice["model"],
        "voiceSpeaker": app_config.elevenlabs_voice_id() if use_eleven else voice["speaker"],
        "voicePace": voice["pace"],
        "kannadaStyle": raw.get("kannada_style", ""),
        "personality": raw["personality"],
        "rules": raw["rules"],
        "createdAt": None,
    }


def _config_view(row: AgentConfig) -> dict[str, Any]:
    return {
        "id": row.id,
        "version": row.version,
        "active": row.active,
        "source": "database",
        "greeting": row.greeting,
        "fallbackLanguage": row.fallback_language,
        "officeVolume": row.office_volume,
        "voiceModel": row.voice_model,
        "voiceSpeaker": row.voice_speaker,
        "voicePace": row.voice_pace,
        "kannadaStyle": row.kannada_style,
        "personality": row.personality,
        "rules": row.rules,
        "createdAt": _as_utc(row.created_at).isoformat(),
    }


def _lead_view(row: PropertyLead) -> dict[str, Any]:
    return {
        "id": row.id,
        "intent": row.intent,
        "propertyType": row.property_type,
        "locality": row.locality,
        "amountInr": row.amount_inr,
        "rawExpression": row.raw_expression,
        "bedrooms": row.bedrooms,
        "sourceRoom": row.source_room,
        "status": row.status,
        "createdAt": _as_utc(row.created_at).isoformat(),
    }


router = APIRouter()


@router.get("/api/agent-config")
def get_agent_config(
    _employee: CurrentEmployee,
    db: DbDep,
) -> dict[str, Any]:
    revisions = db.scalars(select(AgentConfig).order_by(AgentConfig.version.desc())).all()
    active = next((r for r in revisions if r.active), None)
    return {
        "active": _config_view(active) if active is not None else _default_config_dict(),
        "revisions": [_config_view(r) for r in revisions],
    }


@router.put("/api/agent-config")
def publish_agent_config(
    body: AgentConfigPublish,
    actor: AdminEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    current_max = db.scalar(select(func.max(AgentConfig.version))) or 0
    prior_active = db.scalars(select(AgentConfig).where(AgentConfig.active.is_(True))).all()
    for row in prior_active:
        row.active = False

    created = AgentConfig(
        version=int(current_max) + 1,
        active=True,
        greeting=body.greeting,
        fallback_language=body.fallback_language,
        office_volume=body.office_volume,
        voice_model=body.voice_model,
        voice_speaker=body.voice_speaker,
        voice_pace=body.voice_pace,
        kannada_style=body.kannada_style,
        personality=body.personality,
        rules=body.rules,
        updated_by_id=actor.id,
        created_at=now,
    )
    db.add(created)
    db.flush()
    _record_audit(
        db,
        "agent_config.published",
        actor_id=actor.id,
        detail={"version": created.version, "fallbackLanguage": created.fallback_language},
    )
    db.commit()
    db.refresh(created)
    return {"active": _config_view(created)}


@router.post("/api/agent-config/{revision_id}/rollback")
def rollback_agent_config(
    revision_id: str,
    actor: AdminEmployee,
    db: DbDep,
) -> dict[str, Any]:
    target = db.get(AgentConfig, revision_id)
    if target is None:
        raise HTTPException(404, "Agent configuration revision not found.")
    prior_active = db.scalars(select(AgentConfig).where(AgentConfig.active.is_(True))).all()
    for row in prior_active:
        row.active = False
    target.active = True
    _record_audit(
        db,
        "agent_config.rolled_back",
        actor_id=actor.id,
        detail={"version": target.version, "revisionId": target.id},
    )
    db.commit()
    db.refresh(target)
    return {"active": _config_view(target)}


@router.get("/api/leads")
def list_leads(
    _employee: CurrentEmployee,
    db: DbDep,
) -> dict[str, Any]:
    rows = db.scalars(
        select(PropertyLead).order_by(PropertyLead.created_at.desc()).limit(100)
    ).all()
    return {"leads": [_lead_view(r) for r in rows]}
