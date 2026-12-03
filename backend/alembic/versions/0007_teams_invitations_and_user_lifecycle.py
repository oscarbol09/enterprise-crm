"""Add teams, user locale, invitations, and password reset tokens under forced RLS.

Revision ID: 0007_teams_invites_resets
Revises: 0006_contacts_opt_email
Create Date: 2026-12-02
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0007_teams_invites_resets"
down_revision: Union[str, None] = "0006_contacts_opt_email"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_LOCALES = ("es", "en")
_ROLES = ("admin", "sales_manager", "sales_rep", "readonly")
_RLS_TABLES = ("teams", "user_invitations", "password_reset_tokens")


def upgrade() -> None:
    roles_sql = ", ".join(f"'{r}'" for r in _ROLES)
    locales_sql = ", ".join(f"'{loc}'" for loc in _LOCALES)

    op.execute(
        """
        CREATE TABLE teams (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            name VARCHAR(100) NOT NULL,
            description VARCHAR(255),
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT uq_tenant_team_name UNIQUE (tenant_id, name)
        )
        """
    )
    op.execute("CREATE INDEX idx_teams_tenant ON teams(tenant_id)")

    op.execute(
        "ALTER TABLE users ADD CONSTRAINT fk_users_team_id "
        "FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE SET NULL"
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_users_tenant_team ON users(tenant_id, team_id)")
    op.execute("ALTER TABLE users ADD COLUMN locale VARCHAR(10) NOT NULL DEFAULT 'es'")
    op.execute(
        f"ALTER TABLE users ADD CONSTRAINT ck_users_locale CHECK (locale IN ({locales_sql})) NOT VALID"
    )
    op.execute("ALTER TABLE users VALIDATE CONSTRAINT ck_users_locale")

    op.execute(
        f"""
        CREATE TABLE user_invitations (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            email VARCHAR(255) NOT NULL,
            full_name VARCHAR(255) NOT NULL,
            role VARCHAR(50) NOT NULL DEFAULT 'sales_rep',
            team_id UUID REFERENCES teams(id) ON DELETE SET NULL,
            token_hash VARCHAR(64) NOT NULL UNIQUE,
            invited_by UUID REFERENCES users(id) ON DELETE SET NULL,
            expires_at TIMESTAMPTZ NOT NULL,
            accepted_at TIMESTAMPTZ,
            revoked_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT ck_user_invitations_role CHECK (role IN ({roles_sql}))
        )
        """
    )
    op.execute(
        "CREATE INDEX idx_user_invitations_tenant_email "
        "ON user_invitations(tenant_id, lower(email))"
    )

    op.execute(
        """
        CREATE TABLE password_reset_tokens (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token_hash VARCHAR(64) NOT NULL UNIQUE,
            expires_at TIMESTAMPTZ NOT NULL,
            used_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
        )
        """
    )
    op.execute(
        "CREATE INDEX idx_password_reset_tokens_user "
        "ON password_reset_tokens(tenant_id, user_id)"
    )

    for tbl in _RLS_TABLES:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation_{tbl} ON {tbl} "
            "USING (tenant_id = get_current_tenant_id()) "
            "WITH CHECK (tenant_id = get_current_tenant_id())"
        )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION lookup_invitation_by_hash(p_token_hash VARCHAR)
        RETURNS TABLE(tenant_id UUID, invitation_id UUID)
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = public
        AS $$
            SELECT i.tenant_id, i.id AS invitation_id
            FROM user_invitations i
            WHERE i.token_hash = p_token_hash
            LIMIT 1;
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION lookup_invitation_by_hash(VARCHAR) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION lookup_invitation_by_hash(VARCHAR) TO crm_app")

    op.execute(
        """
        CREATE OR REPLACE FUNCTION lookup_password_reset_by_hash(p_token_hash VARCHAR)
        RETURNS TABLE(tenant_id UUID, reset_id UUID)
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = public
        AS $$
            SELECT r.tenant_id, r.id AS reset_id
            FROM password_reset_tokens r
            WHERE r.token_hash = p_token_hash
            LIMIT 1;
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION lookup_password_reset_by_hash(VARCHAR) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION lookup_password_reset_by_hash(VARCHAR) TO crm_app")


def downgrade() -> None:
    op.execute("REVOKE EXECUTE ON FUNCTION lookup_password_reset_by_hash(VARCHAR) FROM crm_app")
    op.execute("DROP FUNCTION IF EXISTS lookup_password_reset_by_hash(VARCHAR)")
    op.execute("REVOKE EXECUTE ON FUNCTION lookup_invitation_by_hash(VARCHAR) FROM crm_app")
    op.execute("DROP FUNCTION IF EXISTS lookup_invitation_by_hash(VARCHAR)")

    for tbl in _RLS_TABLES:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation_{tbl} ON {tbl}")
        op.execute(f"ALTER TABLE {tbl} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY")

    op.execute("DROP TABLE IF EXISTS password_reset_tokens")
    op.execute("DROP TABLE IF EXISTS user_invitations")
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS ck_users_locale")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS locale")
    op.execute("DROP INDEX IF EXISTS idx_users_tenant_team")
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS fk_users_team_id")
    op.execute("DROP TABLE IF EXISTS teams")
