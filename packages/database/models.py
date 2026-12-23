"""SQLAlchemy 2.x models for M2 employee onboarding, roles, sessions, and audit history."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

RoleName = Literal["owner", "manager", "sales", "qa"]
EmployeeStatus = Literal["pending", "active", "deactivated"]
AuthMethod = Literal["password", "google_oidc"]
InvitationStatus = Literal["pending", "used", "revoked", "replaced"]
ThemeChoice = Literal["Light", "Dark", "System"]

DEFAULT_ROLES: tuple[RoleName, ...] = ("owner", "manager", "sales", "qa")


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid4().hex


class Base(DeclarativeBase):
    pass


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    department: Mapped[str] = mapped_column(String(80), nullable=False, default="operations")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    theme_preference: Mapped[str] = mapped_column(String(16), nullable=False, default="Light")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    credentials: Mapped[list[EmployeeCredential]] = relationship(
        back_populates="employee", cascade="all, delete-orphan"
    )
    invitations: Mapped[list[EmployeeInvitation]] = relationship(
        back_populates="employee",
        foreign_keys="EmployeeInvitation.employee_id",
        cascade="all, delete-orphan",
    )
    sessions: Mapped[list[EmployeeSession]] = relationship(
        back_populates="employee", cascade="all, delete-orphan"
    )


class EmployeeCredential(Base):
    __tablename__ = "employee_credentials"
    __table_args__ = (
        UniqueConstraint("employee_id", "method", name="uq_employee_credential_method"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    employee_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False, index=True
    )
    method: Mapped[str] = mapped_column(String(24), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    google_sub: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    google_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    employee: Mapped[Employee] = relationship(back_populates="credentials")


class EmployeeInvitation(Base):
    __tablename__ = "employee_invitations"
    __table_args__ = (Index("ix_invitations_employee_status", "employee_id", "status"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    employee_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    invited_by_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    employee: Mapped[Employee] = relationship(
        back_populates="invitations", foreign_keys=[employee_id]
    )


class EmployeeSession(Base):
    __tablename__ = "employee_sessions"
    __table_args__ = (Index("ix_sessions_employee_revoked", "employee_id", "revoked_at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    employee_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    employee: Mapped[Employee] = relationship(back_populates="sessions")


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"
    __table_args__ = (Index("ix_password_resets_employee_status", "employee_id", "status"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    employee_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("employees.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    employee: Mapped[Employee] = relationship()


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    actor_employee_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True
    )
    target_employee_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )


class Property(Base):
    __tablename__ = "properties"
    __table_args__ = (
        Index("ix_properties_lookup", "status", "transaction", "locality_normalized"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    reference: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    transaction: Mapped[str] = mapped_column(String(16), nullable=False)
    property_type: Mapped[str] = mapped_column(String(24), nullable=False)
    locality: Mapped[str] = mapped_column(String(120), nullable=False)
    locality_normalized: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    bedrooms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price_inr: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    area_sqft: Mapped[int | None] = mapped_column(Integer, nullable=True)
    dimensions: Mapped[str | None] = mapped_column(String(64), nullable=True)
    parking: Mapped[str | None] = mapped_column(String(64), nullable=True)
    lift: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    deposit_inr: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_by_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(200), unique=True, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="faq")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class AgentConfig(Base):
    __tablename__ = "agent_configs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    version: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, index=True)
    greeting: Mapped[str] = mapped_column(Text, nullable=False)
    fallback_language: Mapped[str] = mapped_column(String(8), nullable=False, default="kn")
    office_volume: Mapped[float] = mapped_column(Float, nullable=False, default=0.18)
    voice_model: Mapped[str] = mapped_column(String(32), nullable=False, default="bulbul:v4-flash")
    voice_speaker: Mapped[str] = mapped_column(
        String(80), nullable=False, default="chaitra_kn_conversation"
    )
    voice_pace: Mapped[float] = mapped_column(Float, nullable=False, default=1.05)
    kannada_style: Mapped[str] = mapped_column(Text, nullable=False, default="")
    personality: Mapped[str] = mapped_column(Text, nullable=False)
    rules: Mapped[str] = mapped_column(Text, nullable=False)
    updated_by_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )


class PropertyLead(Base):
    __tablename__ = "property_leads"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    intent: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    property_type: Mapped[str] = mapped_column(String(32), nullable=False)
    locality: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    amount_inr: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    raw_expression: Mapped[str] = mapped_column(Text, nullable=False, default="")
    bedrooms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_room: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="new", index=True)
    assigned_employee_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True
    )
    customer_id: Mapped[str | None] = mapped_column(
        String(32),
        ForeignKey("customer_profiles.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )


class CustomerProfile(Base):
    __tablename__ = "customer_profiles"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    phone_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    phone_last4: Mapped[str] = mapped_column(String(4), nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(8), nullable=False, default="kn")
    preferences_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    owner_employee_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class StaffTask(Base):
    __tablename__ = "staff_tasks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    idempotency_key: Mapped[str] = mapped_column(
        String(120), unique=True, nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open", index=True)
    customer_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("customer_profiles.id", ondelete="SET NULL"), nullable=True
    )
    lead_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("property_leads.id", ondelete="SET NULL"), nullable=True
    )
    assigned_employee_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source_room: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class CallRecord(Base):
    __tablename__ = "call_records"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    room_name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    direction: Mapped[str] = mapped_column(String(16), nullable=False, default="inbound")
    primary_language: Mapped[str] = mapped_column(String(8), nullable=False, default="kn")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    ended_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    turns_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    english_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    matched_property_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    transfer_outcome: Mapped[str] = mapped_column(
        String(32), nullable=False, default="none", index=True
    )
    usage_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    estimated_cost_inr: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    customer_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("customer_profiles.id", ondelete="SET NULL"), nullable=True
    )
    lead_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("property_leads.id", ondelete="SET NULL"), nullable=True
    )
    task_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("staff_tasks.id", ondelete="SET NULL"), nullable=True
    )
    handled_by_employee_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )

    recording: Mapped[RecordingAsset | None] = relationship(
        back_populates="call", uselist=False, cascade="all, delete-orphan"
    )


class RecordingAsset(Base):
    __tablename__ = "recording_assets"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    call_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("call_records.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    storage_key: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    content_type: Mapped[str] = mapped_column(String(64), nullable=False, default="audio/ogg")
    duration_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    capture_status: Mapped[str] = mapped_column(String(24), nullable=False, default="captured")
    consent_status: Mapped[str] = mapped_column(String(24), nullable=False, default="recorded")
    ingestion_status: Mapped[str] = mapped_column(String(24), nullable=False, default="verified")
    retention_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    call: Mapped[CallRecord] = relationship(back_populates="recording")
