"""Add agent_configs and property_leads tables for M2 Deliverable 3.

Revision ID: 0004_agent_config_and_leads
Revises: 0003_properties_and_knowledge
Create Date: 2026-12-23
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0004_agent_config_and_leads"
down_revision = "0003_properties_and_knowledge"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agent_configs",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False, unique=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("greeting", sa.Text(), nullable=False),
        sa.Column("fallback_language", sa.String(length=8), nullable=False, server_default="kn"),
        sa.Column("office_volume", sa.Float(), nullable=False, server_default="0.18"),
        sa.Column(
            "voice_model", sa.String(length=32), nullable=False, server_default="bulbul:v4-flash"
        ),
        sa.Column(
            "voice_speaker",
            sa.String(length=80),
            nullable=False,
            server_default="chaitra_kn_conversation",
        ),
        sa.Column("voice_pace", sa.Float(), nullable=False, server_default="1.05"),
        sa.Column("kannada_style", sa.Text(), nullable=False, server_default=""),
        sa.Column("personality", sa.Text(), nullable=False),
        sa.Column("rules", sa.Text(), nullable=False),
        sa.Column(
            "updated_by_id",
            sa.String(length=32),
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_agent_configs_active", "agent_configs", ["active"])
    op.create_index("ix_agent_configs_created_at", "agent_configs", ["created_at"])

    op.create_table(
        "property_leads",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("intent", sa.String(length=24), nullable=False),
        sa.Column("property_type", sa.String(length=32), nullable=False),
        sa.Column("locality", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("amount_inr", sa.BigInteger(), nullable=True),
        sa.Column("raw_expression", sa.Text(), nullable=False, server_default=""),
        sa.Column("bedrooms", sa.Integer(), nullable=True),
        sa.Column("source_room", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="new"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_property_leads_intent", "property_leads", ["intent"])
    op.create_index("ix_property_leads_status", "property_leads", ["status"])
    op.create_index("ix_property_leads_created_at", "property_leads", ["created_at"])


def downgrade() -> None:
    op.drop_table("property_leads")
    op.drop_table("agent_configs")
