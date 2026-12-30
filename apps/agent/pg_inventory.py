"""PostgreSQL-backed InventoryRepository and internal-citation knowledge lookup for M2."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from apps import config
from apps.agent.inventory import LeadRecord, PropertyListing
from packages.database.models import (
    AgentConfig,
    CallRecord,
    CustomerProfile,
    Employee,
    KnowledgeDocument,
    Property,
    PropertyLead,
    RecordingAsset,
    StaffTask,
)
from packages.database.normalize import PropertyKind, TransactionKind, normalize_locality

DEFAULT_RATES_INR: dict[str, float] = {
    "ROOM_MIN": 0.45,
    "STT_MIN": 0.60,
    "TTS_1K": 1.20,
    "INPUT_1M": 25.0,
    "OUTPUT_1M": 75.0,
}


def estimate_usage_cost_inr(duration_seconds: int, usage_counts: dict[str, Any]) -> float:
    rates = config.rates() or DEFAULT_RATES_INR
    stt_sec = float(usage_counts.get("audio", 0.0) or 0.0)
    tts_chars = int(usage_counts.get("characters", 0) or 0)
    in_tok = int(usage_counts.get("input", 0) or 0)
    out_tok = int(usage_counts.get("output", 0) or 0)
    total = (
        (duration_seconds / 60.0) * rates["ROOM_MIN"]
        + (stt_sec / 60.0) * rates["STT_MIN"]
        + (tts_chars / 1000.0) * rates["TTS_1K"]
        + (in_tok / 1_000_000.0) * rates["INPUT_1M"]
        + (out_tok / 1_000_000.0) * rates["OUTPUT_1M"]
    )
    return round(total, 4)


@dataclass(frozen=True)
class RuntimeAgentConfig:
    version: int
    greeting: str
    fallback_language: str
    office_volume: float
    voice_model: str
    voice_speaker: str
    voice_pace: float
    kannada_style: str
    personality: str
    rules: str


@dataclass(frozen=True)
class KnowledgeCitation:
    document_id: str
    title: str
    category: str
    content: str
    citation_id: str


def _to_listing(row: Property) -> PropertyListing:
    return PropertyListing(
        reference=row.reference,
        transaction=cast(TransactionKind, row.transaction),
        property_type=cast(PropertyKind, row.property_type),
        locality=row.locality,
        price_inr=row.price_inr,
        active=row.status == "active",
        updated_on=row.updated_at.date().isoformat(),
        bedrooms=row.bedrooms,
        area_sqft=row.area_sqft,
        dimensions=row.dimensions,
        parking=row.parking,
        lift=row.lift,
        deposit_inr=row.deposit_inr,
    )


class PostgresInventory:
    """Implements InventoryRepository against dedicated PostgreSQL, excluding withdrawn rows."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def search_rentals(
        self, locality: str, bedrooms: int, max_monthly_inr: int
    ) -> list[PropertyListing]:
        loc = normalize_locality(locality)
        with self._session_factory() as db:
            rows = db.scalars(
                select(Property).where(
                    Property.status == "active",
                    Property.transaction == "rent",
                    Property.locality_normalized == loc,
                    Property.bedrooms == bedrooms,
                    Property.price_inr <= max_monthly_inr,
                )
            ).all()
            return [_to_listing(row) for row in rows]

    def search_sales(
        self,
        locality: str,
        property_type: PropertyKind | None,
        max_inr: int,
        bedrooms: int | None = None,
    ) -> list[PropertyListing]:
        loc = normalize_locality(locality)
        with self._session_factory() as db:
            stmt = select(Property).where(
                Property.status == "active",
                Property.transaction == "buy",
                Property.locality_normalized == loc,
                Property.price_inr <= max_inr,
            )
            if property_type is not None:
                stmt = stmt.where(Property.property_type == property_type)
            if bedrooms is not None and bedrooms > 0:
                stmt = stmt.where(Property.bedrooms == bedrooms)
            return [_to_listing(row) for row in db.scalars(stmt).all()]

    def search_leases(
        self,
        locality: str,
        property_type: PropertyKind | None,
        max_monthly_inr: int,
    ) -> list[PropertyListing]:
        loc = normalize_locality(locality)
        with self._session_factory() as db:
            stmt = select(Property).where(
                Property.status == "active",
                Property.transaction == "lease",
                Property.locality_normalized == loc,
                Property.price_inr <= max_monthly_inr,
            )
            if property_type is not None:
                stmt = stmt.where(Property.property_type == property_type)
            return [_to_listing(row) for row in db.scalars(stmt).all()]

    def search_knowledge(self, query: str) -> list[KnowledgeCitation]:
        """Return matching active policies/FAQs with internal citation IDs."""
        terms = [t for t in query.casefold().split() if t]
        if not terms:
            return []
        with self._session_factory() as db:
            docs = db.scalars(
                select(KnowledgeDocument).where(KnowledgeDocument.active.is_(True))
            ).all()
            return [
                KnowledgeCitation(
                    document_id=doc.id,
                    title=doc.title,
                    category=doc.category,
                    content=doc.content,
                    citation_id=f"knowledge:{doc.id}:{doc.title}",
                )
                for doc in docs
                if any(
                    term in doc.title.casefold() or term in doc.content.casefold() for term in terms
                )
            ]

    def load_active_config(self) -> RuntimeAgentConfig | None:
        """Load the latest active AI configuration revision from PostgreSQL, if any."""
        with self._session_factory() as db:
            row = db.scalar(
                select(AgentConfig)
                .where(AgentConfig.active.is_(True))
                .order_by(AgentConfig.version.desc())
            )
            if row is None:
                return None
            return RuntimeAgentConfig(
                version=row.version,
                greeting=row.greeting,
                fallback_language=row.fallback_language,
                office_volume=row.office_volume,
                voice_model=row.voice_model,
                voice_speaker=row.voice_speaker,
                voice_pace=row.voice_pace,
                kannada_style=row.kannada_style,
                personality=row.personality,
                rules=row.rules,
            )

    def save_lead(self, lead: LeadRecord, *, source_room: str = "") -> str:
        """Persist a captured buyer/seller/lessor/seeker lead into PostgreSQL."""
        extras: list[str] = []
        if lead.raw_expression:
            extras.append(lead.raw_expression)
        if lead.size_text:
            extras.append(f"size:{lead.size_text}")
        if lead.timeline:
            extras.append(f"timeline:{lead.timeline}")
        if lead.whatsapp_opt_in is not None:
            extras.append(f"whatsapp:{'yes' if lead.whatsapp_opt_in else 'no'}")
        if lead.caller_name:
            extras.append(f"caller:{lead.caller_name}")
        with self._session_factory() as db:
            row = PropertyLead(
                intent=lead.intent,
                property_type=lead.property_type,
                locality=lead.locality,
                amount_inr=lead.amount_inr,
                raw_expression=" | ".join(extras),
                bedrooms=lead.bedrooms,
                source_room=source_room,
                status="new",
            )
            db.add(row)
            db.commit()
            return row.id

    def _pick_assignee_id(self, db: Session) -> str | None:
        for role in ("sales", "manager", "owner"):
            emp = db.scalar(
                select(Employee)
                .where(Employee.status == "active", Employee.role == role)
                .order_by(Employee.created_at.asc())
            )
            if emp is not None:
                return emp.id
        return None

    def save_staff_task(
        self,
        kind: str,
        *,
        source_room: str,
        summary: str = "",
        lead_id: str | None = None,
    ) -> tuple[str, str | None]:
        """Idempotently persist a handover or callback task for a live room."""
        key = f"{source_room or 'room'}:{kind}"
        with self._session_factory() as db:
            existing = db.scalar(select(StaffTask).where(StaffTask.idempotency_key == key))
            if existing is not None:
                return existing.id, existing.assigned_employee_id
            assignee_id = self._pick_assignee_id(db)
            row = StaffTask(
                idempotency_key=key,
                kind=kind if kind in ("handover", "callback", "follow_up") else "follow_up",
                status="open",
                lead_id=lead_id,
                assigned_employee_id=assignee_id,
                source_room=source_room,
                summary=summary or f"Live call {kind} requested in {source_room}.",
            )
            db.add(row)
            db.commit()
            return row.id, assignee_id

    def _upsert_caller_customer(
        self,
        db: Session,
        *,
        caller_phone: str | None,
        caller_name: str,
        primary_language: str,
    ) -> str | None:
        digits = re.sub(r"\D+", "", caller_phone or "")
        if len(digits) < 10 or len(digits) > 15:
            return None
        phone_hash = hashlib.sha256(digits.encode("utf-8")).hexdigest()
        last4 = digits[-4:]
        existing = db.scalar(
            select(CustomerProfile).where(
                CustomerProfile.phone_hash == phone_hash,
                CustomerProfile.deleted_at.is_(None),
            )
        )
        if existing is not None:
            if caller_name and (
                not existing.display_name or existing.display_name.startswith("Caller")
            ):
                existing.display_name = caller_name[:160]
            if primary_language:
                existing.preferred_language = primary_language
            db.flush()
            return existing.id
        display = caller_name[:160] if caller_name else f"Caller ••••{last4}"
        cust = CustomerProfile(
            phone_hash=phone_hash,
            phone_last4=last4,
            display_name=display,
            preferred_language=primary_language or "kn",
            preferences_json="{}",
            owner_employee_id=self._pick_assignee_id(db),
        )
        db.add(cust)
        db.flush()
        return cust.id

    def save_call_record(
        self,
        *,
        room_name: str,
        primary_language: str,
        started_at: datetime,
        ended_at: datetime,
        turns: list[dict[str, Any]],
        matched_property_ids: list[str],
        transfer_outcome: str,
        usage_counts: dict[str, Any],
        lead_id: str | None = None,
        task_id: str | None = None,
        handled_by_employee_id: str | None = None,
        direction: str = "browser_trial",
        english_summary: str | None = None,
        recording: dict[str, Any] | None = None,
        caller_phone: str | None = None,
        extracted: dict[str, Any] | None = None,
    ) -> str:
        """Persist a completed live call record into PostgreSQL (idempotent by room_name)."""
        duration = max(0, round((ended_at - started_at).total_seconds()))
        ext = extracted or {}
        usage_payload: dict[str, Any] = {
            "stt_seconds": round(float(usage_counts.get("audio", 0.0) or 0.0), 2),
            "tts_chars": int(usage_counts.get("characters", 0) or 0),
            "llm_input_tokens": int(usage_counts.get("input", 0) or 0),
            "llm_output_tokens": int(usage_counts.get("output", 0) or 0),
        }
        if ext:
            usage_payload["extracted"] = ext
        if caller_phone:
            digits = re.sub(r"\D+", "", caller_phone)
            if len(digits) >= 10:
                usage_payload["caller_phone"] = (
                    f"+{digits}"
                    if not caller_phone.strip().startswith("+")
                    else caller_phone.strip()
                )
        cost_inr = estimate_usage_cost_inr(duration, usage_counts)
        if not english_summary and ext.get("summary"):
            english_summary = str(ext["summary"]).strip()
        if not english_summary:
            parts = [
                f"{primary_language.upper()} call ({duration}s, {len(turns)} turn(s))",
            ]
            if matched_property_ids:
                parts.append(f"matched {', '.join(matched_property_ids)}")
            if lead_id:
                parts.append("captured lead")
            if transfer_outcome != "none":
                parts.append(f"outcome: {transfer_outcome}")
            english_summary = "; ".join(parts) + "."

        with self._session_factory() as db:
            existing = db.scalar(select(CallRecord).where(CallRecord.room_name == room_name))
            if existing is not None:
                return existing.id
            customer_id = self._upsert_caller_customer(
                db,
                caller_phone=caller_phone,
                caller_name=str(ext.get("caller_name") or "").strip(),
                primary_language=primary_language or "kn",
            )
            final_lead_id = lead_id
            if final_lead_id is None and (
                ext.get("intent") or ext.get("property_type") or ext.get("area")
            ):
                ext_intent = str(ext.get("intent") or "buy")
                if ext_intent not in ("buy", "rent", "lease_seek", "pg", "sell", "lease_offer"):
                    ext_intent = "buy"
                extras = [
                    p
                    for p in (
                        str(ext.get("budget") or "").strip(),
                        f"details:{ext['details']}" if ext.get("details") else "",
                        f"timeline:{ext['how_soon']}" if ext.get("how_soon") else "",
                        f"caller:{ext['caller_name']}" if ext.get("caller_name") else "",
                    )
                    if p
                ]
                auto_lead = PropertyLead(
                    intent=ext_intent,
                    property_type=str(ext.get("property_type") or "property")[:64],
                    locality=str(ext.get("area") or "Belagavi")[:120],
                    amount_inr=ext.get("budget_inr"),
                    raw_expression=" | ".join(extras)[:500],
                    bedrooms=ext.get("bedrooms"),
                    source_room=room_name,
                    status="new",
                )
                db.add(auto_lead)
                db.flush()
                final_lead_id = auto_lead.id

            effective_outcome = transfer_outcome
            if effective_outcome == "none" and ext.get("callback_needed"):
                effective_outcome = "callback_scheduled"

            ended_utc = ended_at if ended_at.tzinfo else ended_at.replace(tzinfo=UTC)
            row = CallRecord(
                room_name=room_name,
                direction=direction,
                primary_language=primary_language or "kn",
                started_at=started_at if started_at.tzinfo else started_at.replace(tzinfo=UTC),
                ended_at=ended_utc,
                duration_seconds=duration,
                turns_json=json.dumps(turns, ensure_ascii=False),
                english_summary=english_summary,
                matched_property_ids_json=json.dumps(matched_property_ids, ensure_ascii=False),
                transfer_outcome=effective_outcome,
                usage_json=json.dumps(usage_payload, ensure_ascii=False),
                estimated_cost_inr=cost_inr,
                customer_id=customer_id,
                lead_id=final_lead_id,
                task_id=task_id,
                handled_by_employee_id=handled_by_employee_id,
            )
            db.add(row)
            db.flush()
            if recording and recording.get("storage_key"):
                retention_days = int(recording.get("retention_days", 90))
                db.add(
                    RecordingAsset(
                        call_id=row.id,
                        storage_key=str(recording["storage_key"]),
                        content_type=str(recording.get("content_type", "audio/wav")),
                        duration_seconds=int(recording.get("duration_seconds") or duration),
                        size_bytes=int(recording.get("size_bytes") or 0),
                        capture_status="captured",
                        consent_status="recorded",
                        ingestion_status="verified",
                        retention_days=retention_days,
                        expires_at=ended_utc + timedelta(days=retention_days),
                    )
                )
            db.commit()
            return row.id
