"""Add lead_status, stage/status CHECK constraints, and partial lead index on contacts.

Revision ID: 0008_leads_status_constraints
Revises: 0007_teams_invites_resets
Create Date: 2026-12-03 02:40:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008_leads_status_constraints"
down_revision: str | Sequence[str] | None = "0007_teams_invites_resets"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_VALID_LEAD_STATUSES = "('new', 'attempting', 'connected', 'qualified', 'unqualified')"
_VALID_LIFECYCLE_STAGES = "('lead', 'marketing_qualified', 'sales_qualified', 'customer', 'churned')"


def upgrade() -> None:
    op.add_column(
        "contacts",
        sa.Column(
            "lead_status",
            sa.String(length=30),
            nullable=False,
            server_default="new",
        ),
    )

    op.execute(
        f"""
        UPDATE contacts
        SET lifecycle_stage = 'lead'
        WHERE lifecycle_stage NOT IN {_VALID_LIFECYCLE_STAGES}
        """
    )

    op.execute(
        f"""
        ALTER TABLE contacts
        ADD CONSTRAINT ck_contacts_lead_status
        CHECK (lead_status IN {_VALID_LEAD_STATUSES}) NOT VALID
        """
    )
    op.execute("ALTER TABLE contacts VALIDATE CONSTRAINT ck_contacts_lead_status")

    op.execute(
        f"""
        ALTER TABLE contacts
        ADD CONSTRAINT ck_contacts_lifecycle_stage
        CHECK (lifecycle_stage IN {_VALID_LIFECYCLE_STAGES}) NOT VALID
        """
    )
    op.execute("ALTER TABLE contacts VALIDATE CONSTRAINT ck_contacts_lifecycle_stage")

    op.create_index(
        "idx_contacts_tenant_lead_status",
        "contacts",
        ["tenant_id", "lead_status"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("idx_contacts_tenant_lead_status", table_name="contacts")
    op.execute("ALTER TABLE contacts DROP CONSTRAINT IF EXISTS ck_contacts_lifecycle_stage")
    op.execute("ALTER TABLE contacts DROP CONSTRAINT IF EXISTS ck_contacts_lead_status")
    op.drop_column("contacts", "lead_status")
