"""Add call_records and recording_assets tables for M2 Deliverable 5.

Revision ID: 0006_call_history_and_recordings
Revises: 0005_customers_and_tasks
Create Date: 2026-12-23
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0006_call_history_and_recordings"
down_revision = "0005_customers_and_tasks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "call_records",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("room_name", sa.String(length=120), nullable=False, unique=True),
        sa.Column("direction", sa.String(length=16), nullable=False, server_default="inbound"),
        sa.Column("primary_language", sa.String(length=8), nullable=False, server_default="kn"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("turns_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("english_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("matched_property_ids_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("transfer_outcome", sa.String(length=32), nullable=False, server_default="none"),
        sa.Column("usage_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("estimated_cost_inr", sa.Float(), nullable=False, server_default="0"),
        sa.Column(
            "customer_id",
            sa.String(length=32),
            sa.ForeignKey("customer_profiles.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "lead_id",
            sa.String(length=32),
            sa.ForeignKey("property_leads.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "task_id",
            sa.String(length=32),
            sa.ForeignKey("staff_tasks.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "handled_by_employee_id",
            sa.String(length=32),
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_call_records_room_name", "call_records", ["room_name"], unique=True)
    op.create_index("ix_call_records_started_at", "call_records", ["started_at"])
    op.create_index("ix_call_records_transfer_outcome", "call_records", ["transfer_outcome"])
    op.create_index("ix_call_records_created_at", "call_records", ["created_at"])

    op.create_table(
        "recording_assets",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column(
            "call_id",
            sa.String(length=32),
            sa.ForeignKey("call_records.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("storage_key", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("content_type", sa.String(length=64), nullable=False, server_default="audio/ogg"),
        sa.Column("duration_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column(
            "capture_status", sa.String(length=24), nullable=False, server_default="captured"
        ),
        sa.Column(
            "consent_status", sa.String(length=24), nullable=False, server_default="recorded"
        ),
        sa.Column(
            "ingestion_status", sa.String(length=24), nullable=False, server_default="verified"
        ),
        sa.Column("retention_days", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_recording_assets_call_id", "recording_assets", ["call_id"], unique=True)
    op.create_index("ix_recording_assets_expires_at", "recording_assets", ["expires_at"])
    op.create_index("ix_recording_assets_deleted_at", "recording_assets", ["deleted_at"])


def downgrade() -> None:
    op.drop_index("ix_recording_assets_deleted_at", table_name="recording_assets")
    op.drop_index("ix_recording_assets_expires_at", table_name="recording_assets")
    op.drop_index("ix_recording_assets_call_id", table_name="recording_assets")
    op.drop_table("recording_assets")

    op.drop_index("ix_call_records_created_at", table_name="call_records")
    op.drop_index("ix_call_records_transfer_outcome", table_name="call_records")
    op.drop_index("ix_call_records_started_at", table_name="call_records")
    op.drop_index("ix_call_records_room_name", table_name="call_records")
    op.drop_table("call_records")
