"""Keyset pagination indexes for interactions and default grants for the runtime role.

The interaction timelines page by (occurred_at DESC, id DESC); without `id` in the index the
tie-breaker forces an extra sort. Default privileges make tables created by later migrations
reachable by `crm_app` without each migration re-running a blanket GRANT.

Revision ID: 0003_keyset_default_grants
Revises: 0002_b2b_graph_fx
Create Date: 2026-12-02
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0003_keyset_default_grants"
down_revision: Union[str, None] = "0002_b2b_graph_fx"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_INTERACTION_SCOPES = ("contact", "deal", "account")


def upgrade() -> None:
    for scope in _INTERACTION_SCOPES:
        op.execute(f"DROP INDEX IF EXISTS idx_interactions_tenant_{scope}")
        op.execute(
            f"CREATE INDEX idx_interactions_tenant_{scope} "
            f"ON interactions(tenant_id, {scope}_id, occurred_at DESC, id DESC)"
        )

    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO crm_app"
    )
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO crm_app")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO crm_app")


def downgrade() -> None:
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE EXECUTE ON FUNCTIONS FROM crm_app")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM crm_app")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM crm_app"
    )
    for scope in _INTERACTION_SCOPES:
        op.execute(f"DROP INDEX IF EXISTS idx_interactions_tenant_{scope}")
        op.execute(
            f"CREATE INDEX idx_interactions_tenant_{scope} "
            f"ON interactions(tenant_id, {scope}_id, occurred_at DESC)"
        )
