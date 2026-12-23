"""M2 Deliverable 4: Customer profiles, verification-gated recall, lead ownership, and idempotent tasks."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from apps.api.onboarding import (
    CurrentEmployee,
    DbDep,
    NowDep,
    _as_utc,
    _record_audit,
)
from packages.database.models import CustomerProfile, Employee, PropertyLead, StaffTask

TaskKind = Literal["handover", "callback", "follow_up"]
TaskStatus = Literal["open", "in_progress", "completed", "cancelled"]
LanguageCode = Literal["kn", "en", "hi", "mr"]


def _normalize_phone(raw: str) -> tuple[str, str]:
    digits = re.sub(r"\D+", "", raw)
    if len(digits) < 10 or len(digits) > 15:
        raise HTTPException(422, "Provide a valid phone number.")
    return hashlib.sha256(digits.encode("utf-8")).hexdigest(), digits[-4:]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CustomerCreate(StrictModel):
    phone: str = Field(min_length=10, max_length=24)
    display_name: str = Field(min_length=1, max_length=160)
    preferred_language: LanguageCode = "kn"
    preferences: dict[str, Any] = Field(default_factory=dict)
    owner_employee_id: str | None = None


class CustomerUpdate(StrictModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=160)
    preferred_language: LanguageCode | None = None
    preferences: dict[str, Any] | None = None
    owner_employee_id: str | None = None


class CustomerRecallRequest(StrictModel):
    phone: str = Field(min_length=10, max_length=24)
    verified: bool = Field(
        default=False,
        description="Must be True and match caller verification before any history is recalled.",
    )
    verification_name: str | None = Field(default=None, max_length=160)


class LeadAssignRequest(StrictModel):
    employee_id: str = Field(min_length=1, max_length=64)


class TaskCreateRequest(StrictModel):
    idempotency_key: str = Field(min_length=3, max_length=120)
    kind: TaskKind
    customer_id: str | None = None
    lead_id: str | None = None
    assigned_employee_id: str | None = None
    source_room: str = Field(default="", max_length=120)
    summary: str = Field(default="", max_length=2000)


class TaskUpdateRequest(StrictModel):
    status: TaskStatus


def _customer_view(row: CustomerProfile) -> dict[str, Any]:
    return {
        "id": row.id,
        "phoneMasked": f"••••{row.phone_last4}",
        "displayName": row.display_name,
        "preferredLanguage": row.preferred_language,
        "preferences": json.loads(row.preferences_json),
        "ownerEmployeeId": row.owner_employee_id,
        "updatedAt": _as_utc(row.updated_at).isoformat(),
    }


def _task_view(row: StaffTask) -> dict[str, Any]:
    return {
        "id": row.id,
        "idempotencyKey": row.idempotency_key,
        "kind": row.kind,
        "status": row.status,
        "customerId": row.customer_id,
        "leadId": row.lead_id,
        "assignedEmployeeId": row.assigned_employee_id,
        "sourceRoom": row.source_room,
        "summary": row.summary,
        "createdAt": _as_utc(row.created_at).isoformat(),
    }


def _select_available_assignee(
    db: DbDep,
    *,
    requested_employee_id: str | None,
    customer_id: str | None,
) -> str | None:
    """Route to requested employee or customer owner if active, else sales, else manager/owner."""
    candidates: list[str] = []
    if requested_employee_id:
        candidates.append(requested_employee_id)
    if customer_id:
        cust = db.get(CustomerProfile, customer_id)
        if cust and cust.deleted_at is None and cust.owner_employee_id:
            candidates.append(cust.owner_employee_id)
    for emp_id in candidates:
        emp = db.get(Employee, emp_id)
        if emp is not None and emp.status == "active":
            return emp.id
    for role in ("sales", "manager", "owner"):
        fallback = db.scalar(
            select(Employee)
            .where(Employee.status == "active", Employee.role == role)
            .order_by(Employee.created_at.asc())
        )
        if fallback is not None:
            return fallback.id
    return None


router = APIRouter()


@router.post("/api/customers", status_code=201)
def create_customer(
    body: CustomerCreate,
    actor: CurrentEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    phone_hash, last4 = _normalize_phone(body.phone)
    existing = db.scalar(select(CustomerProfile).where(CustomerProfile.phone_hash == phone_hash))
    if existing is not None and existing.deleted_at is None:
        raise HTTPException(409, "Customer profile already exists for this phone number.")
    owner_id = body.owner_employee_id
    if owner_id is not None:
        owner = db.get(Employee, owner_id)
        if owner is None or owner.status != "active":
            raise HTTPException(400, "Assigned owner must be an active employee.")
    row = CustomerProfile(
        phone_hash=phone_hash,
        phone_last4=last4,
        display_name=body.display_name,
        preferred_language=body.preferred_language,
        preferences_json=json.dumps(body.preferences, sort_keys=True),
        owner_employee_id=owner_id,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    _record_audit(
        db,
        "customer.created",
        actor_id=actor.id,
        detail={"customerId": row.id, "ownerEmployeeId": owner_id},
    )
    db.commit()
    db.refresh(row)
    return {"customer": _customer_view(row)}


@router.get("/api/customers")
def list_customers(
    _actor: CurrentEmployee,
    db: DbDep,
) -> dict[str, Any]:
    rows = db.scalars(
        select(CustomerProfile)
        .where(CustomerProfile.deleted_at.is_(None))
        .order_by(CustomerProfile.updated_at.desc())
        .limit(100)
    ).all()
    return {"customers": [_customer_view(r) for r in rows]}


@router.post("/api/customers/recall")
def recall_customer_history(
    body: CustomerRecallRequest,
    actor: CurrentEmployee,
    db: DbDep,
) -> dict[str, Any]:
    """Never reveal customer history or preferences on a shared phone without verification."""
    phone_hash, _ = _normalize_phone(body.phone)
    row = db.scalar(
        select(CustomerProfile).where(
            CustomerProfile.phone_hash == phone_hash,
            CustomerProfile.deleted_at.is_(None),
        )
    )
    if row is None:
        return {"verified": False, "found": False, "history": None}

    name_matches = (
        body.verification_name is None
        or body.verification_name.strip().casefold() == row.display_name.strip().casefold()
    )
    if not body.verified or not name_matches:
        _record_audit(
            db,
            "customer.recall_denied",
            actor_id=actor.id,
            detail={"customerId": row.id},
        )
        db.commit()
        return {"verified": False, "found": True, "history": None}

    leads = db.scalars(
        select(PropertyLead)
        .where(PropertyLead.customer_id == row.id)
        .order_by(PropertyLead.created_at.desc())
        .limit(10)
    ).all()
    _record_audit(
        db,
        "customer.recall_granted",
        actor_id=actor.id,
        detail={"customerId": row.id},
    )
    db.commit()
    return {
        "verified": True,
        "found": True,
        "history": {
            "customer": _customer_view(row),
            "leadIds": [lead.id for lead in leads],
        },
    }


@router.patch("/api/customers/{customer_id}")
def update_customer(
    customer_id: str,
    body: CustomerUpdate,
    actor: CurrentEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    row = db.get(CustomerProfile, customer_id)
    if row is None or row.deleted_at is not None:
        raise HTTPException(404, "Customer profile not found.")
    updates = body.model_dump(exclude_unset=True)
    if "owner_employee_id" in updates and updates["owner_employee_id"] is not None:
        owner = db.get(Employee, updates["owner_employee_id"])
        if owner is None or owner.status != "active":
            raise HTTPException(400, "Assigned owner must be an active employee.")
    if "preferences" in updates and updates["preferences"] is not None:
        row.preferences_json = json.dumps(updates.pop("preferences"), sort_keys=True)
    for field, value in updates.items():
        setattr(row, field, value)
    row.updated_at = now
    _record_audit(
        db,
        "customer.updated",
        actor_id=actor.id,
        detail={"customerId": row.id},
    )
    db.commit()
    db.refresh(row)
    return {"customer": _customer_view(row)}


@router.delete("/api/customers/{customer_id}")
def delete_customer(
    customer_id: str,
    actor: CurrentEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    row = db.get(CustomerProfile, customer_id)
    if row is None or row.deleted_at is not None:
        raise HTTPException(404, "Customer profile not found.")
    row.preferences_json = "{}"
    row.deleted_at = now
    row.updated_at = now
    _record_audit(
        db,
        "customer.deleted",
        actor_id=actor.id,
        detail={"customerId": row.id},
    )
    db.commit()
    return {"deleted": True, "customerId": row.id}


@router.patch("/api/leads/{lead_id}/assign")
def assign_lead_owner(
    lead_id: str,
    body: LeadAssignRequest,
    actor: CurrentEmployee,
    db: DbDep,
) -> dict[str, Any]:
    lead = db.get(PropertyLead, lead_id)
    if lead is None:
        raise HTTPException(404, "Lead not found.")
    emp = db.get(Employee, body.employee_id)
    if emp is None or emp.status != "active":
        raise HTTPException(400, "Lead can only be assigned to an active employee.")
    lead.assigned_employee_id = emp.id
    _record_audit(
        db,
        "lead.assigned",
        actor_id=actor.id,
        target_id=emp.id,
        detail={"leadId": lead.id},
    )
    db.commit()
    return {"leadId": lead.id, "assignedEmployeeId": emp.id}


@router.post("/api/tasks")
def create_idempotent_task(
    body: TaskCreateRequest,
    actor: CurrentEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    """Create a handover or callback task safely on retry (no duplicate tasks)."""
    existing = db.scalar(select(StaffTask).where(StaffTask.idempotency_key == body.idempotency_key))
    if existing is not None:
        return {"created": False, "task": _task_view(existing)}

    assignee = _select_available_assignee(
        db,
        requested_employee_id=body.assigned_employee_id,
        customer_id=body.customer_id,
    )
    task = StaffTask(
        idempotency_key=body.idempotency_key,
        kind=body.kind,
        status="open",
        customer_id=body.customer_id,
        lead_id=body.lead_id,
        assigned_employee_id=assignee,
        source_room=body.source_room,
        summary=body.summary,
        created_at=now,
        updated_at=now,
    )
    db.add(task)
    db.flush()
    _record_audit(
        db,
        "task.created",
        actor_id=actor.id,
        target_id=assignee,
        detail={"taskId": task.id, "kind": task.kind, "idempotencyKey": task.idempotency_key},
    )
    db.commit()
    db.refresh(task)
    return {"created": True, "task": _task_view(task)}


@router.get("/api/tasks")
def list_tasks(
    _actor: CurrentEmployee,
    db: DbDep,
) -> dict[str, Any]:
    rows = db.scalars(select(StaffTask).order_by(StaffTask.created_at.desc()).limit(100)).all()
    return {"tasks": [_task_view(r) for r in rows]}


@router.patch("/api/tasks/{task_id}")
def update_task_status(
    task_id: str,
    body: TaskUpdateRequest,
    actor: CurrentEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    task = db.get(StaffTask, task_id)
    if task is None:
        raise HTTPException(404, "Task not found.")
    task.status = body.status
    task.updated_at = now
    _record_audit(
        db,
        "task.updated",
        actor_id=actor.id,
        detail={"taskId": task.id, "status": task.status},
    )
    db.commit()
    db.refresh(task)
    return {"task": _task_view(task)}
