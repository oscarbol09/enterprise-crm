"""Constrain users.role to the four roles the application understands.

`role` was free text, so a typo or a hand-written insert could create a user whose role no
permission check recognises. The constraint is added NOT VALID and validated separately so
existing rows are checked without holding an exclusive lock for the whole scan.

Revision ID: 0005_users_role_check
Revises: 0004_tenants_rls
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0005_users_role_check"
down_revision: Union[str, None] = "0004_tenants_rls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Kept literal on purpose: migrations must not depend on application code that may change.
_ROLES = ("admin", "sales_manager", "sales_rep", "readonly")


def upgrade() -> None:
    allowed = ", ".join(f"'{role}'" for role in _ROLES)
    op.execute(f"ALTER TABLE users ADD CONSTRAINT ck_users_role CHECK (role IN ({allowed})) NOT VALID")
    op.execute("ALTER TABLE users VALIDATE CONSTRAINT ck_users_role")


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_role")
