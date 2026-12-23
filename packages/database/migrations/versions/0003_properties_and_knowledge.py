"""Add properties and knowledge_documents tables for M2 Deliverable 2.

Revision ID: 0003_properties_and_knowledge
Revises: 0002_password_recovery
Create Date: 2026-12-23
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_properties_and_knowledge"
down_revision = "0002_password_recovery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "properties",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("reference", sa.String(length=64), nullable=False, unique=True),
        sa.Column("transaction", sa.String(length=16), nullable=False),
        sa.Column("property_type", sa.String(length=24), nullable=False),
        sa.Column("locality", sa.String(length=120), nullable=False),
        sa.Column("locality_normalized", sa.String(length=120), nullable=False),
        sa.Column("bedrooms", sa.Integer(), nullable=True),
        sa.Column("price_inr", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("area_sqft", sa.Integer(), nullable=True),
        sa.Column("dimensions", sa.String(length=64), nullable=True),
        sa.Column("parking", sa.String(length=64), nullable=True),
        sa.Column("lift", sa.Boolean(), nullable=True),
        sa.Column("deposit_inr", sa.BigInteger(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "updated_by_id",
            sa.String(length=32),
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_properties_reference", "properties", ["reference"], unique=True)
    op.create_index("ix_properties_locality_normalized", "properties", ["locality_normalized"])
    op.create_index(
        "ix_properties_lookup",
        "properties",
        ["status", "transaction", "locality_normalized"],
    )

    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("title", sa.String(length=200), nullable=False, unique=True),
        sa.Column("category", sa.String(length=32), nullable=False, server_default="faq"),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "updated_by_id",
            sa.String(length=32),
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_knowledge_documents_title", "knowledge_documents", ["title"], unique=True)


def downgrade() -> None:
    op.drop_table("knowledge_documents")
    op.drop_table("properties")
