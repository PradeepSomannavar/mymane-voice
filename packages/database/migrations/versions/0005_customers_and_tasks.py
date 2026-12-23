"""Add customer_profiles, staff_tasks, and lead ownership columns for M2 Deliverable 4.

Revision ID: 0005_customers_and_tasks
Revises: 0004_agent_config_and_leads
Create Date: 2026-12-23
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_customers_and_tasks"
down_revision = "0004_agent_config_and_leads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "customer_profiles",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("phone_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("phone_last4", sa.String(length=4), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("preferred_language", sa.String(length=8), nullable=False, server_default="kn"),
        sa.Column("preferences_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column(
            "owner_employee_id",
            sa.String(length=32),
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_customer_profiles_phone_hash", "customer_profiles", ["phone_hash"])
    op.create_index(
        "ix_customer_profiles_owner_employee_id", "customer_profiles", ["owner_employee_id"]
    )

    with op.batch_alter_table("property_leads") as batch:
        batch.add_column(sa.Column("assigned_employee_id", sa.String(length=32), nullable=True))
        batch.add_column(sa.Column("customer_id", sa.String(length=32), nullable=True))
        batch.create_foreign_key(
            "fk_property_leads_assigned_employee",
            "employees",
            ["assigned_employee_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_foreign_key(
            "fk_property_leads_customer",
            "customer_profiles",
            ["customer_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_index("ix_property_leads_assigned_employee_id", ["assigned_employee_id"])
        batch.create_index("ix_property_leads_customer_id", ["customer_id"])

    op.create_table(
        "staff_tasks",
        sa.Column("id", sa.String(length=32), primary_key=True),
        sa.Column("idempotency_key", sa.String(length=120), nullable=False, unique=True),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="open"),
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
            "assigned_employee_id",
            sa.String(length=32),
            sa.ForeignKey("employees.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("source_room", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_staff_tasks_idempotency_key", "staff_tasks", ["idempotency_key"])
    op.create_index("ix_staff_tasks_kind", "staff_tasks", ["kind"])
    op.create_index("ix_staff_tasks_status", "staff_tasks", ["status"])
    op.create_index("ix_staff_tasks_assigned_employee_id", "staff_tasks", ["assigned_employee_id"])
    op.create_index("ix_staff_tasks_created_at", "staff_tasks", ["created_at"])


def downgrade() -> None:
    op.drop_table("staff_tasks")
    with op.batch_alter_table("property_leads") as batch:
        batch.drop_index("ix_property_leads_customer_id")
        batch.drop_index("ix_property_leads_assigned_employee_id")
        batch.drop_constraint("fk_property_leads_customer", type_="foreignkey")
        batch.drop_constraint("fk_property_leads_assigned_employee", type_="foreignkey")
        batch.drop_column("customer_id")
        batch.drop_column("assigned_employee_id")
    op.drop_table("customer_profiles")
