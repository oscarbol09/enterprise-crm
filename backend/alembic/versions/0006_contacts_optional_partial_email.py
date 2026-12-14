"""Make contact email optional, lowercase, and unique only among non-deleted contacts.

`contacts.email` previously forced NOT NULL and a global UNIQUE(tenant_id, email)
constraint, forcing delete/merge/rollback paths to mangle emails with synthetic
suffixes. Replacing it with a partial functional unique index over
`(tenant_id, lower(email)) WHERE deleted_at IS NULL AND email IS NOT NULL` lets
contacts exist without email and allows reusing emails after soft deletion.

Revision ID: 0006_contacts_opt_email
Revises: 0005_users_role_check
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0006_contacts_opt_email"
down_revision: Union[str, None] = "0005_users_role_check"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "UPDATE contacts SET email = split_part(email, '#deleted-', 1) "
        "WHERE deleted_at IS NOT NULL AND email LIKE '%#deleted-%'"
    )
    op.execute(
        "UPDATE contacts SET email = split_part(email, '#merged-', 1) "
        "WHERE deleted_at IS NOT NULL AND email LIKE '%#merged-%'"
    )
    op.execute(
        "UPDATE contacts SET email = lower(trim(email)) "
        "WHERE email IS NOT NULL AND email <> lower(trim(email))"
    )
    op.execute("ALTER TABLE contacts ALTER COLUMN email DROP NOT NULL")
    op.execute("ALTER TABLE contacts DROP CONSTRAINT IF EXISTS uq_tenant_contact_email")
    op.execute("DROP INDEX IF EXISTS idx_contacts_tenant_email")
    op.execute(
        "CREATE UNIQUE INDEX uq_tenant_contact_email_active "
        "ON contacts (tenant_id, lower(email)) "
        "WHERE deleted_at IS NULL AND email IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX idx_contacts_tenant_email "
        "ON contacts (tenant_id, lower(email)) "
        "WHERE deleted_at IS NULL AND email IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_tenant_contact_email_active")
    op.execute("DROP INDEX IF EXISTS idx_contacts_tenant_email")
    op.execute("CREATE INDEX idx_contacts_tenant_email ON contacts (tenant_id, email)")
    op.execute("ALTER TABLE contacts ALTER COLUMN email SET NOT NULL")
    op.execute("ALTER TABLE contacts ADD CONSTRAINT uq_tenant_contact_email UNIQUE (tenant_id, email)")
