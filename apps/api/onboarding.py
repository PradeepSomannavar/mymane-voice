"""M2 Deliverable 1a: invitation-only employee onboarding, roles, activation, and audit APIs.

Enforces server-side RBAC, single-use expiring activation links, explicit authenticated
second-method linking (never auto-merging by email), deactivation, and audit logging.
No public registration is permitted.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, Header, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from packages.database.models import (
    DEFAULT_ROLES,
    AuditEvent,
    Employee,
    EmployeeCredential,
    EmployeeInvitation,
    EmployeeSession,
    PasswordResetToken,
    RoleName,
    ThemeChoice,
    utcnow,
)
from packages.database.session import create_session_factory, database_url, get_engine

HASHER = PasswordHasher()
INVITE_TTL_HOURS = 24
SESSION_TTL_HOURS = 12
PASSWORD_RESET_TTL_MINUTES = 60
RECORDING_PLAYBACK_ROLES: tuple[str, ...] = ("owner", "manager", "qa")
GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


@dataclass(frozen=True)
class VerifiedGoogleIdentity:
    sub: str
    email: str
    email_verified: bool


GoogleVerifier = Callable[[str], VerifiedGoogleIdentity]
ResetDispatcher = Callable[[str, str], None]


def verify_google_claims(claims: dict[str, Any], expected_client_id: str) -> VerifiedGoogleIdentity:
    """Validate verified Google OpenID Connect ID-token claims against the configured client ID."""
    if not expected_client_id:
        raise HTTPException(503, "Google OpenID Connect client ID is not configured.")
    if claims.get("aud") != expected_client_id:
        raise HTTPException(401, "Google token audience mismatch.")
    if claims.get("iss") not in GOOGLE_ISSUERS:
        raise HTTPException(401, "Google token issuer mismatch.")
    sub = str(claims.get("sub") or "").strip()
    email = str(claims.get("email") or "").strip()
    verified_raw = claims.get("email_verified")
    email_verified = verified_raw is True or str(verified_raw).lower() == "true"
    if not sub or not email:
        raise HTTPException(401, "Google token is missing required identity fields.")
    return VerifiedGoogleIdentity(sub=sub, email=email, email_verified=email_verified)


def _default_google_verifier(id_token: str) -> VerifiedGoogleIdentity:
    client_id = os.getenv("GOOGLE_OIDC_CLIENT_ID", "").strip()
    if not client_id:
        raise HTTPException(
            503,
            "Google OpenID Connect verifier is not configured. Set GOOGLE_OIDC_CLIENT_ID.",
        )
    query = urllib.parse.urlencode({"id_token": id_token})
    url = f"https://oauth2.googleapis.com/tokeninfo?{query}"
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            claims = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        raise HTTPException(401, "Could not verify Google OpenID Connect token.") from exc
    return verify_google_claims(claims, client_id)


def _noop_reset_dispatcher(_email: str, _token: str) -> None:
    return None


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _normalize_email(email: str) -> str:
    cleaned = email.strip().casefold()
    if "@" not in cleaned or cleaned.startswith("@") or cleaned.endswith("@"):
        raise HTTPException(422, "Provide a valid email address.")
    return cleaned


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _allowed_domains() -> set[str]:
    raw = os.getenv("MYMANE_ALLOWED_EMAIL_DOMAINS", "").strip()
    if not raw:
        return set()
    return {part.strip().casefold().lstrip("@") for part in raw.split(",") if part.strip()}


def _check_domain(email: str) -> None:
    domains = _allowed_domains()
    if not domains:
        return
    domain = email.rsplit("@", 1)[1]
    if domain not in domains:
        raise HTTPException(403, "Email domain is not permitted for employee onboarding.")


def _validate_password(password: str) -> None:
    if len(password) < 12:
        raise HTTPException(422, "Password must be at least 12 characters long.")


def _record_audit(
    db: Session,
    action: str,
    *,
    actor_id: str | None = None,
    target_id: str | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditEvent(
            actor_employee_id=actor_id,
            target_employee_id=target_id,
            action=action,
            detail=json.dumps(detail or {}, sort_keys=True),
            created_at=utcnow(),
        )
    )


def _issue_session(db: Session, employee: Employee, *, now: datetime | None = None) -> str:
    ts = now or utcnow()
    raw = secrets.token_urlsafe(32)
    db.add(
        EmployeeSession(
            employee_id=employee.id,
            token_hash=_hash_token(raw),
            expires_at=ts + timedelta(hours=SESSION_TTL_HOURS),
            created_at=ts,
        )
    )
    return raw


def _issue_invitation(
    db: Session,
    employee: Employee,
    *,
    invited_by_id: str | None,
    ttl_hours: int = INVITE_TTL_HOURS,
    now: datetime | None = None,
) -> tuple[EmployeeInvitation, str]:
    ts = now or utcnow()
    raw = secrets.token_urlsafe(32)
    invite = EmployeeInvitation(
        employee_id=employee.id,
        invited_by_id=invited_by_id,
        token_hash=_hash_token(raw),
        status="pending",
        expires_at=ts + timedelta(hours=ttl_hours),
        created_at=ts,
    )
    db.add(invite)
    return invite, raw


def _employee_view(employee: Employee) -> dict[str, Any]:
    methods = sorted(c.method for c in employee.credentials)
    return {
        "id": employee.id,
        "email": employee.email,
        "fullName": employee.full_name,
        "role": employee.role,
        "department": employee.department,
        "status": employee.status,
        "themePreference": employee.theme_preference,
        "methods": methods,
    }


def _load_valid_invitation(db: Session, raw_token: str, now: datetime) -> EmployeeInvitation:
    invite = db.scalar(
        select(EmployeeInvitation).where(EmployeeInvitation.token_hash == _hash_token(raw_token))
    )
    if invite is None:
        raise HTTPException(400, "Activation link is invalid.")
    if invite.status == "used":
        raise HTTPException(410, "Activation link has already been used.")
    if invite.status == "revoked":
        raise HTTPException(410, "Activation link has been revoked.")
    if invite.status == "replaced":
        raise HTTPException(410, "Activation link was replaced by a newer invitation.")
    if _as_utc(invite.expires_at) <= now:
        raise HTTPException(410, "Activation link has expired.")
    employee = invite.employee
    if employee.status == "deactivated":
        raise HTTPException(403, "Employee account is deactivated.")
    if employee.status == "active":
        raise HTTPException(409, "Employee account is already active.")
    return invite


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class BootstrapOwnerRequest(StrictModel):
    email: str = Field(min_length=3, max_length=320)
    full_name: str = Field(min_length=1, max_length=160)
    department: str = Field(default="management", min_length=1, max_length=80)
    password: str = Field(min_length=12, max_length=256)


class CreateEmployeeRequest(StrictModel):
    email: str = Field(min_length=3, max_length=320)
    full_name: str = Field(min_length=1, max_length=160)
    role: RoleName
    department: str = Field(default="operations", min_length=1, max_length=80)
    ttl_hours: int = Field(default=INVITE_TTL_HOURS, ge=1, le=168)


class PasswordLoginRequest(StrictModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=256)


class GoogleLoginRequest(StrictModel):
    id_token: str = Field(min_length=1, max_length=4096)


class ActivatePasswordRequest(StrictModel):
    token: str = Field(min_length=8, max_length=256)
    password: str = Field(min_length=12, max_length=256)


class ActivateGoogleRequest(StrictModel):
    token: str = Field(min_length=8, max_length=256)
    id_token: str = Field(min_length=1, max_length=4096)


class LinkMethodRequest(StrictModel):
    confirm: bool = Field(description="Explicit authenticated confirmation before linking.")
    password: str | None = Field(default=None, min_length=12, max_length=256)
    google_id_token: str | None = Field(default=None, min_length=1, max_length=4096)


class ThemePreferenceRequest(StrictModel):
    theme: ThemeChoice


class PasswordResetRequestBody(StrictModel):
    email: str = Field(min_length=3, max_length=320)


class PasswordResetConfirmBody(StrictModel):
    token: str = Field(min_length=8, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


def get_db() -> Iterator[Session]:
    url = database_url()
    if not url:
        raise HTTPException(503, "Database is not configured. Set DATABASE_URL.")
    factory = create_session_factory(get_engine(url))
    db = factory()
    try:
        yield db
    finally:
        db.close()


def get_google_verifier() -> GoogleVerifier:
    return _default_google_verifier


def get_reset_dispatcher() -> ResetDispatcher:
    return _noop_reset_dispatcher


def get_now() -> datetime:
    return utcnow()


DbDep = Annotated[Session, Depends(get_db)]
NowDep = Annotated[datetime, Depends(get_now)]
GoogleDep = Annotated[GoogleVerifier, Depends(get_google_verifier)]
ResetDispatchDep = Annotated[ResetDispatcher, Depends(get_reset_dispatcher)]


def get_current_employee(
    db: DbDep,
    now: NowDep,
    authorization: Annotated[str | None, Header()] = None,
) -> Employee:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Authentication required.")
    raw = authorization.removeprefix("Bearer ").strip()
    if not raw:
        raise HTTPException(401, "Authentication required.")
    session = db.scalar(
        select(EmployeeSession).where(EmployeeSession.token_hash == _hash_token(raw))
    )
    if session is None or session.revoked_at is not None or _as_utc(session.expires_at) <= now:
        raise HTTPException(401, "Session is invalid or expired.")
    employee = session.employee
    if employee.status != "active":
        raise HTTPException(403, "Employee account is not active.")
    return employee


CurrentEmployee = Annotated[Employee, Depends(get_current_employee)]


def require_admin(actor: CurrentEmployee) -> Employee:
    if actor.role not in ("owner", "manager"):
        raise HTTPException(403, "Administrator role required.")
    return actor


AdminEmployee = Annotated[Employee, Depends(require_admin)]

router = APIRouter()


@router.post("/api/onboarding/bootstrap", status_code=201)
def bootstrap_owner(
    body: BootstrapOwnerRequest,
    response: Response,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    count = db.scalar(select(func.count()).select_from(Employee)) or 0
    if count > 0:
        raise HTTPException(409, "Initial owner already exists. Use administrator invitations.")
    email = _normalize_email(body.email)
    _check_domain(email)
    _validate_password(body.password)

    owner = Employee(
        email=email,
        full_name=body.full_name,
        role="owner",
        department=body.department,
        status="active",
        created_at=now,
        activated_at=now,
    )
    db.add(owner)
    db.flush()
    db.add(
        EmployeeCredential(
            employee_id=owner.id,
            method="password",
            password_hash=HASHER.hash(body.password),
            created_at=now,
        )
    )
    token = _issue_session(db, owner, now=now)
    _record_audit(
        db,
        "owner.bootstrapped",
        actor_id=owner.id,
        target_id=owner.id,
        detail={"role": "owner", "department": owner.department},
    )
    db.commit()
    db.refresh(owner)
    response.headers["Cache-Control"] = "no-store"
    return {"employee": _employee_view(owner), "sessionToken": token}


@router.post("/api/auth/login")
def login_password(
    body: PasswordLoginRequest,
    response: Response,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    email = _normalize_email(body.email)
    employee = db.scalar(select(Employee).where(Employee.email == email))
    if employee is None or employee.status != "active":
        raise HTTPException(401, "Invalid credentials.")
    cred = next((c for c in employee.credentials if c.method == "password"), None)
    if cred is None or not cred.password_hash:
        raise HTTPException(401, "Invalid credentials.")
    try:
        HASHER.verify(cred.password_hash, body.password)
    except VerifyMismatchError as exc:
        raise HTTPException(401, "Invalid credentials.") from exc
    token = _issue_session(db, employee, now=now)
    _record_audit(
        db, "auth.login", actor_id=employee.id, target_id=employee.id, detail={"method": "password"}
    )
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"employee": _employee_view(employee), "sessionToken": token}


@router.post("/api/auth/google")
def login_google(
    body: GoogleLoginRequest,
    response: Response,
    db: DbDep,
    verifier: GoogleDep,
    now: NowDep,
) -> dict[str, Any]:
    identity = verifier(body.id_token)
    if not identity.email_verified:
        raise HTTPException(403, "Google account email must be verified.")
    cred = db.scalar(
        select(EmployeeCredential).where(
            EmployeeCredential.method == "google_oidc",
            EmployeeCredential.google_sub == identity.sub,
        )
    )
    if cred is None:
        # Never auto-provision or auto-merge accounts by email during sign-in.
        raise HTTPException(403, "Google account is not linked to an active employee.")
    employee = cred.employee
    if employee.status != "active":
        raise HTTPException(403, "Employee account is not active.")
    token = _issue_session(db, employee, now=now)
    _record_audit(
        db,
        "auth.login",
        actor_id=employee.id,
        target_id=employee.id,
        detail={"method": "google_oidc"},
    )
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"employee": _employee_view(employee), "sessionToken": token}


@router.get("/api/auth/me")
def me(employee: CurrentEmployee) -> dict[str, Any]:
    return {"employee": _employee_view(employee)}


@router.post("/api/auth/logout-all")
def logout_all(
    employee: CurrentEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    sessions = db.scalars(
        select(EmployeeSession).where(
            EmployeeSession.employee_id == employee.id,
            EmployeeSession.revoked_at.is_(None),
        )
    ).all()
    for sess in sessions:
        sess.revoked_at = now
    _record_audit(
        db,
        "sessions.revoked_all",
        actor_id=employee.id,
        target_id=employee.id,
        detail={"count": len(sessions)},
    )
    db.commit()
    return {"revokedSessions": len(sessions)}


@router.post("/api/auth/link-method")
def link_second_method(
    body: LinkMethodRequest,
    employee: CurrentEmployee,
    db: DbDep,
    verifier: GoogleDep,
    now: NowDep,
) -> dict[str, Any]:
    if not body.confirm:
        raise HTTPException(400, "Explicit confirmation is required before linking a method.")
    if bool(body.password) == bool(body.google_id_token):
        raise HTTPException(422, "Provide either password or google_id_token to link.")

    existing = {c.method for c in employee.credentials}
    if body.password is not None:
        if "password" in existing:
            raise HTTPException(409, "Password login is already linked.")
        _validate_password(body.password)
        db.add(
            EmployeeCredential(
                employee_id=employee.id,
                method="password",
                password_hash=HASHER.hash(body.password),
                created_at=now,
            )
        )
        linked = "password"
    else:
        assert body.google_id_token is not None
        if "google_oidc" in existing:
            raise HTTPException(409, "Google sign-in is already linked.")
        identity = verifier(body.google_id_token)
        if not identity.email_verified:
            raise HTTPException(403, "Google account email must be verified.")
        if _normalize_email(identity.email) != employee.email:
            raise HTTPException(403, "Google account email does not match this employee.")
        taken = db.scalar(
            select(EmployeeCredential).where(EmployeeCredential.google_sub == identity.sub)
        )
        if taken is not None:
            raise HTTPException(409, "Google account is already linked to another employee.")
        db.add(
            EmployeeCredential(
                employee_id=employee.id,
                method="google_oidc",
                google_sub=identity.sub,
                google_email=_normalize_email(identity.email),
                created_at=now,
            )
        )
        linked = "google_oidc"

    _record_audit(
        db,
        "credential.linked",
        actor_id=employee.id,
        target_id=employee.id,
        detail={"method": linked},
    )
    db.commit()
    db.refresh(employee)
    return {"employee": _employee_view(employee)}


@router.post("/api/admin/employees", status_code=201)
def create_pending_employee(
    body: CreateEmployeeRequest,
    response: Response,
    actor: AdminEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    if body.role not in DEFAULT_ROLES:
        raise HTTPException(422, "Unsupported role.")
    if body.role == "owner" and actor.role != "owner":
        raise HTTPException(403, "Only an owner can create another owner account.")
    email = _normalize_email(body.email)
    _check_domain(email)
    if db.scalar(select(Employee).where(Employee.email == email)) is not None:
        raise HTTPException(409, "An employee with this email already exists.")

    employee = Employee(
        email=email,
        full_name=body.full_name,
        role=body.role,
        department=body.department,
        status="pending",
        created_at=now,
    )
    db.add(employee)
    db.flush()
    invite, raw_token = _issue_invitation(
        db, employee, invited_by_id=actor.id, ttl_hours=body.ttl_hours, now=now
    )
    _record_audit(
        db,
        "employee.created",
        actor_id=actor.id,
        target_id=employee.id,
        detail={"role": employee.role, "department": employee.department},
    )
    _record_audit(
        db,
        "invitation.issued",
        actor_id=actor.id,
        target_id=employee.id,
        detail={"invitationId": invite.id},
    )
    db.commit()
    db.refresh(employee)
    response.headers["Cache-Control"] = "no-store"
    return {
        "employee": _employee_view(employee),
        "invitation": {
            "id": invite.id,
            "token": raw_token,
            "expiresAt": _as_utc(invite.expires_at).isoformat(),
        },
    }


@router.get("/api/admin/employees")
def list_employees(
    _actor: AdminEmployee,
    db: DbDep,
) -> dict[str, Any]:
    rows = db.scalars(select(Employee).order_by(Employee.created_at.asc())).all()
    return {"employees": [_employee_view(row) for row in rows]}


@router.post("/api/admin/employees/{employee_id}/resend-invite")
def resend_invitation(
    employee_id: str,
    response: Response,
    actor: AdminEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(404, "Employee not found.")
    if employee.status != "pending":
        raise HTTPException(409, "Only pending employees can receive activation invitations.")
    if employee.role == "owner" and actor.role != "owner":
        raise HTTPException(403, "Only an owner can manage owner invitations.")

    prior = db.scalars(
        select(EmployeeInvitation).where(
            EmployeeInvitation.employee_id == employee.id,
            EmployeeInvitation.status == "pending",
        )
    ).all()
    for old in prior:
        old.status = "replaced"
        old.revoked_at = now
    invite, raw_token = _issue_invitation(db, employee, invited_by_id=actor.id, now=now)
    _record_audit(
        db,
        "invitation.resent",
        actor_id=actor.id,
        target_id=employee.id,
        detail={"replaced": len(prior), "invitationId": invite.id},
    )
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return {
        "invitation": {
            "id": invite.id,
            "token": raw_token,
            "expiresAt": _as_utc(invite.expires_at).isoformat(),
        }
    }


@router.post("/api/admin/employees/{employee_id}/revoke-invite")
def revoke_invitations(
    employee_id: str,
    actor: AdminEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(404, "Employee not found.")
    if employee.role == "owner" and actor.role != "owner":
        raise HTTPException(403, "Only an owner can revoke owner invitations.")
    pending = db.scalars(
        select(EmployeeInvitation).where(
            EmployeeInvitation.employee_id == employee.id,
            EmployeeInvitation.status == "pending",
        )
    ).all()
    for inv in pending:
        inv.status = "revoked"
        inv.revoked_at = now
    _record_audit(
        db,
        "invitation.revoked",
        actor_id=actor.id,
        target_id=employee.id,
        detail={"count": len(pending)},
    )
    db.commit()
    return {"revokedInvitations": len(pending)}


@router.post("/api/admin/employees/{employee_id}/deactivate")
def deactivate_employee(
    employee_id: str,
    actor: AdminEmployee,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(404, "Employee not found.")
    if employee.id == actor.id:
        raise HTTPException(400, "An administrator cannot deactivate their own account.")
    if employee.role == "owner" and actor.role != "owner":
        raise HTTPException(403, "Only an owner can deactivate another owner.")

    employee.status = "deactivated"
    employee.deactivated_at = now
    pending = db.scalars(
        select(EmployeeInvitation).where(
            EmployeeInvitation.employee_id == employee.id,
            EmployeeInvitation.status == "pending",
        )
    ).all()
    for inv in pending:
        inv.status = "revoked"
        inv.revoked_at = now
    sessions = db.scalars(
        select(EmployeeSession).where(
            EmployeeSession.employee_id == employee.id,
            EmployeeSession.revoked_at.is_(None),
        )
    ).all()
    for sess in sessions:
        sess.revoked_at = now
    _record_audit(
        db,
        "employee.deactivated",
        actor_id=actor.id,
        target_id=employee.id,
        detail={"revokedInvitations": len(pending), "revokedSessions": len(sessions)},
    )
    db.commit()
    db.refresh(employee)
    return {"employee": _employee_view(employee)}


@router.get("/api/admin/audit")
def list_audit_events(
    _actor: AdminEmployee,
    db: DbDep,
) -> dict[str, Any]:
    events = db.scalars(select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(100)).all()
    return {
        "events": [
            {
                "id": ev.id,
                "actorEmployeeId": ev.actor_employee_id,
                "targetEmployeeId": ev.target_employee_id,
                "action": ev.action,
                "detail": json.loads(ev.detail),
                "createdAt": _as_utc(ev.created_at).isoformat(),
            }
            for ev in events
        ]
    }


@router.post("/api/onboarding/activate/password")
def activate_with_password(
    body: ActivatePasswordRequest,
    response: Response,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    _validate_password(body.password)
    invite = _load_valid_invitation(db, body.token, now)
    employee = invite.employee
    invite.status = "used"
    invite.used_at = now
    employee.status = "active"
    employee.activated_at = now
    db.add(
        EmployeeCredential(
            employee_id=employee.id,
            method="password",
            password_hash=HASHER.hash(body.password),
            created_at=now,
        )
    )
    token = _issue_session(db, employee, now=now)
    _record_audit(
        db,
        "employee.activated",
        actor_id=employee.id,
        target_id=employee.id,
        detail={"method": "password", "role": employee.role},
    )
    db.commit()
    db.refresh(employee)
    response.headers["Cache-Control"] = "no-store"
    return {"employee": _employee_view(employee), "sessionToken": token}


@router.post("/api/onboarding/activate/google")
def activate_with_google(
    body: ActivateGoogleRequest,
    response: Response,
    db: DbDep,
    verifier: GoogleDep,
    now: NowDep,
) -> dict[str, Any]:
    invite = _load_valid_invitation(db, body.token, now)
    employee = invite.employee
    identity = verifier(body.id_token)
    if not identity.email_verified:
        raise HTTPException(403, "Google account email must be verified.")
    if _normalize_email(identity.email) != employee.email:
        raise HTTPException(403, "Google account email does not match the invitation.")
    taken = db.scalar(
        select(EmployeeCredential).where(EmployeeCredential.google_sub == identity.sub)
    )
    if taken is not None:
        raise HTTPException(409, "Google account is already linked to another employee.")

    invite.status = "used"
    invite.used_at = now
    employee.status = "active"
    employee.activated_at = now
    db.add(
        EmployeeCredential(
            employee_id=employee.id,
            method="google_oidc",
            google_sub=identity.sub,
            google_email=_normalize_email(identity.email),
            created_at=now,
        )
    )
    token = _issue_session(db, employee, now=now)
    _record_audit(
        db,
        "employee.activated",
        actor_id=employee.id,
        target_id=employee.id,
        detail={"method": "google_oidc", "role": employee.role},
    )
    db.commit()
    db.refresh(employee)
    response.headers["Cache-Control"] = "no-store"
    return {"employee": _employee_view(employee), "sessionToken": token}


@router.patch("/api/auth/me/theme")
def update_theme_preference(
    body: ThemePreferenceRequest,
    employee: CurrentEmployee,
    db: DbDep,
) -> dict[str, Any]:
    employee.theme_preference = body.theme
    _record_audit(
        db,
        "employee.theme_updated",
        actor_id=employee.id,
        target_id=employee.id,
        detail={"theme": body.theme},
    )
    db.commit()
    db.refresh(employee)
    return {"employee": _employee_view(employee)}


@router.post("/api/auth/password-reset/request")
def request_password_reset(
    body: PasswordResetRequestBody,
    db: DbDep,
    now: NowDep,
    dispatcher: ResetDispatchDep,
) -> dict[str, Any]:
    """Issue a single-use recovery token for active password-enabled employees only.

    Never reveals whether an email exists and never provisions a pending/unknown employee.
    """
    email = _normalize_email(body.email)
    employee = db.scalar(select(Employee).where(Employee.email == email))
    if employee is not None and employee.status == "active":
        has_password = any(c.method == "password" for c in employee.credentials)
        if has_password:
            prior = db.scalars(
                select(PasswordResetToken).where(
                    PasswordResetToken.employee_id == employee.id,
                    PasswordResetToken.status == "pending",
                )
            ).all()
            for old in prior:
                old.status = "replaced"
                old.revoked_at = now
            raw = secrets.token_urlsafe(32)
            db.add(
                PasswordResetToken(
                    employee_id=employee.id,
                    token_hash=_hash_token(raw),
                    status="pending",
                    expires_at=now + timedelta(minutes=PASSWORD_RESET_TTL_MINUTES),
                    created_at=now,
                )
            )
            _record_audit(
                db,
                "password.reset_requested",
                actor_id=employee.id,
                target_id=employee.id,
                detail={"replaced": len(prior)},
            )
            db.commit()
            dispatcher(employee.email, raw)
    return {"accepted": True}


@router.post("/api/auth/password-reset/confirm")
def confirm_password_reset(
    body: PasswordResetConfirmBody,
    db: DbDep,
    now: NowDep,
) -> dict[str, Any]:
    _validate_password(body.new_password)
    record = db.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == _hash_token(body.token))
    )
    if record is None:
        raise HTTPException(400, "Password recovery link is invalid.")
    if record.status != "pending":
        raise HTTPException(410, f"Password recovery link is {record.status}.")
    if _as_utc(record.expires_at) <= now:
        raise HTTPException(410, "Password recovery link has expired.")
    employee = record.employee
    if employee.status != "active":
        raise HTTPException(403, "Employee account is not active.")
    cred = next((c for c in employee.credentials if c.method == "password"), None)
    if cred is None:
        raise HTTPException(400, "Password recovery is unavailable for this account.")

    cred.password_hash = HASHER.hash(body.new_password)
    record.status = "used"
    record.used_at = now

    # Revoke all active sessions on password reset.
    sessions = db.scalars(
        select(EmployeeSession).where(
            EmployeeSession.employee_id == employee.id,
            EmployeeSession.revoked_at.is_(None),
        )
    ).all()
    for sess in sessions:
        sess.revoked_at = now
    _record_audit(
        db,
        "password.recovered",
        actor_id=employee.id,
        target_id=employee.id,
        detail={"revokedSessions": len(sessions)},
    )
    db.commit()
    return {"reset": True, "revokedSessions": len(sessions)}


@router.get("/api/recordings/{recording_id}/access")
def check_recording_access(
    recording_id: str,
    employee: CurrentEmployee,
    db: DbDep,
) -> dict[str, Any]:
    """Enforce server-side role permissions for private call recording playback."""
    if employee.role not in RECORDING_PLAYBACK_ROLES:
        _record_audit(
            db,
            "recording.access_denied",
            actor_id=employee.id,
            target_id=employee.id,
            detail={"recordingId": recording_id, "role": employee.role},
        )
        db.commit()
        raise HTTPException(403, "Your role does not permit recording playback.")
    _record_audit(
        db,
        "recording.access_granted",
        actor_id=employee.id,
        target_id=employee.id,
        detail={"recordingId": recording_id, "role": employee.role},
    )
    db.commit()
    return {
        "recordingId": recording_id,
        "authorized": True,
        "role": employee.role,
    }
