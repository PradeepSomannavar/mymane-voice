"""Add password_reset_tokens table for M2 Deliverable 1b password recovery.

Revision ID: 0002_password_recovery
Revises: 0001_initial_onboarding
Create Date: 2026-12-23
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_password_recovery"
down_revision = "0001_initial_onboarding"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "password_reset_tokens",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column(
            "employee_id",
            sa.String(length=32),
            sa.ForeignKey("employees.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_password_reset_tokens_token_hash", "password_reset_tokens", ["token_hash"])
    op.create_index(
        "ix_password_resets_employee_status",
        "password_reset_tokens",
        ["employee_id", "status"],
    )


def downgrade() -> None:
    op.drop_table("password_reset_tokens")
