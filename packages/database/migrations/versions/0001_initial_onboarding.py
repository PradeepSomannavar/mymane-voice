"""Initial M2 employee onboarding, credentials, invitations, sessions, and audit tables.

Revision ID: 0001_initial_onboarding
Revises:
Create Date: 2026-12-23
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_initial_onboarding"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "employees",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("email", sa.String(length=320), nullable=False, unique=True),
        sa.Column("full_name", sa.String(length=160), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("department", sa.String(length=80), nullable=False, server_default="operations"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("theme_preference", sa.String(length=16), nullable=False, server_default="Light"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deactivated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_employees_email", "employees", ["email"], unique=True)

    op.create_table(
        "employee_credentials",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column(
            "employee_id",
            sa.String(length=32),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("method", sa.String(length=24), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("google_sub", sa.String(length=255), nullable=True, unique=True),
        sa.Column("google_email", sa.String(length=320), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("employee_id", "method", name="uq_employee_credential_method"),
    )
    op.create_index("ix_employee_credentials_employee_id", "employee_credentials", ["employee_id"])

    op.create_table(
        "employee_invitations",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column(
            "employee_id",
            sa.String(length=32),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "invited_by_id",
            sa.String(length=32),
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_employee_invitations_token_hash", "employee_invitations", ["token_hash"])
    op.create_index(
        "ix_invitations_employee_status", "employee_invitations", ["employee_id", "status"]
    )

    op.create_table(
        "employee_sessions",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column(
            "employee_id",
            sa.String(length=32),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_employee_sessions_token_hash", "employee_sessions", ["token_hash"])
    op.create_index(
        "ix_sessions_employee_revoked", "employee_sessions", ["employee_id", "revoked_at"]
    )

    op.create_table(
        "audit_events",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column(
            "actor_employee_id",
            sa.String(length=32),
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "target_employee_id",
            sa.String(length=32),
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_events_actor_employee_id", "audit_events", ["actor_employee_id"])
    op.create_index("ix_audit_events_target_employee_id", "audit_events", ["target_employee_id"])
    op.create_index("ix_audit_events_action", "audit_events", ["action"])
    op.create_index("ix_audit_events_created_at", "audit_events", ["created_at"])


def downgrade() -> None:
    op.drop_table("audit_events")
    op.drop_table("employee_sessions")
    op.drop_table("employee_invitations")
    op.drop_table("employee_credentials")
    op.drop_table("employees")
