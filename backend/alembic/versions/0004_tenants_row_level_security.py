"""Row level security on the tenants table.

`crm_app` could read every workspace's name, slug and settings, and delete workspaces,
because `tenants` was the only table outside RLS. The runtime role now sees and changes only
the row bound by `app.current_tenant_id`, and cannot delete tenants. Lookups that run before a
tenant is known (registration, login by slug) go through `lookup_tenant_by_slug`, which only
returns the id and active flag.

Revision ID: 0004_tenants_rls
Revises: 0003_keyset_default_grants
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0004_tenants_rls"
down_revision: Union[str, None] = "0003_keyset_default_grants"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION lookup_tenant_by_slug(p_slug VARCHAR)
        RETURNS TABLE (tenant_id UUID, is_active BOOLEAN)
        LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public AS $$
        BEGIN
            RETURN QUERY
            SELECT t.id, t.is_active FROM tenants t WHERE t.slug = lower(p_slug);
        END;
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION lookup_tenant_by_slug(VARCHAR) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION lookup_tenant_by_slug(VARCHAR) TO crm_app")

    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenants FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_self_access ON tenants "
        "FOR ALL USING (id = get_current_tenant_id()) "
        "WITH CHECK (id = get_current_tenant_id())"
    )
    op.execute("REVOKE DELETE, TRUNCATE ON tenants FROM crm_app")


def downgrade() -> None:
    op.execute("GRANT DELETE ON tenants TO crm_app")
    op.execute("DROP POLICY IF EXISTS tenant_self_access ON tenants")
    op.execute("ALTER TABLE tenants NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenants DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION IF EXISTS lookup_tenant_by_slug(VARCHAR)")
