"""
Provisions the least-privilege runtime role before Alembic migrations run.

Usage (as the migration/owner role, i.e. MIGRATION_DATABASE_URL):

    python -m src.core.db_bootstrap && alembic upgrade head

The role is created on first run and its password is reset on every run, so rotating
CRM_APP_DB_PASSWORD only requires redeploying. Role attributes are re-asserted each time
to undo any manual drift (for example someone granting BYPASSRLS by hand).
"""

import asyncio

import asyncpg
import structlog

from src.core.config import settings
from src.core.logging import configure_logging

logger = structlog.get_logger(__name__)

APP_ROLE = "crm_app"
_ROLE_ATTRIBUTES = "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT"


def _asyncpg_dsn(sqlalchemy_url: str) -> str:
    return sqlalchemy_url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def provision_app_role(conn: asyncpg.Connection, password: str) -> bool:
    """Creates or updates `crm_app`. Returns True when the role was newly created."""
    exists = await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", APP_ROLE)
    verb = "ALTER" if exists else "CREATE"
    # DDL cannot take bind parameters; format(%L) quotes the password server-side.
    statement = await conn.fetchval(
        f"SELECT format('{verb} ROLE {APP_ROLE} WITH {_ROLE_ATTRIBUTES} PASSWORD %L', $1::text)",
        password,
    )
    await conn.execute(statement)
    return not exists


async def main() -> None:
    configure_logging()
    if not settings.MIGRATION_DATABASE_URL:
        raise SystemExit("MIGRATION_DATABASE_URL is required to provision the runtime database role")
    if not settings.CRM_APP_DB_PASSWORD:
        raise SystemExit("CRM_APP_DB_PASSWORD is required to provision the runtime database role")

    conn = await asyncpg.connect(_asyncpg_dsn(settings.MIGRATION_DATABASE_URL))
    try:
        created = await provision_app_role(conn, settings.CRM_APP_DB_PASSWORD)
    finally:
        await conn.close()
    logger.info("Runtime database role provisioned", role=APP_ROLE, created=created)


if __name__ == "__main__":
    asyncio.run(main())
