"""
Schema invariants checked against a migrated PostgreSQL database.

Alembic is the only schema source, so these tests guard the properties a hand-written
migration could silently break: ORM/DB column parity, forced RLS on every tenant table,
and the privileges of the runtime role. Skipped when TEST_POSTGRES_URL is not set.
"""

import os
import uuid

import asyncpg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine
from src.core.database import Base
from src.core.db_bootstrap import APP_ROLE, _asyncpg_dsn, provision_app_role
from src.models import entities  # noqa: F401  (registers ORM tables)

POSTGRES_URL = os.getenv("TEST_POSTGRES_URL")
MIGRATION_URL = os.getenv("TEST_MIGRATION_POSTGRES_URL")
pytestmark = [
    pytest.mark.postgres,
    pytest.mark.skipif(not POSTGRES_URL, reason="TEST_POSTGRES_URL not set; run in PostgreSQL CI"),
]


async def _fetch(sql: str) -> list[tuple]:
    assert POSTGRES_URL is not None
    engine = create_async_engine(POSTGRES_URL)
    try:
        async with engine.connect() as conn:
            return [tuple(r) for r in (await conn.execute(text(sql))).all()]
    finally:
        await engine.dispose()


async def test_orm_columns_match_migrated_schema() -> None:
    rows = await _fetch(
        "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'"
    )
    db_columns: dict[str, set[str]] = {}
    for table, column in rows:
        db_columns.setdefault(table, set()).add(column)

    mismatches = {}
    for table in Base.metadata.sorted_tables:
        orm_columns = {c.name for c in table.columns}
        live = db_columns.get(table.name, set())
        if orm_columns != live:
            mismatches[table.name] = {
                "missing_in_db": sorted(orm_columns - live),
                "missing_in_orm": sorted(live - orm_columns),
            }
    assert mismatches == {}


async def test_every_tenant_table_enforces_forced_rls_with_check() -> None:
    tenant_tables = {
        r[0]
        for r in await _fetch(
            "SELECT table_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND column_name = 'tenant_id'"
        )
    }
    flags = {
        r[0]: (r[1], r[2])
        for r in await _fetch(
            "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c "
            "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind = 'r'"
        )
    }
    policies = {
        r[0]: (r[1], r[2])
        for r in await _fetch("SELECT tablename, qual, with_check FROM pg_policies WHERE schemaname = 'public'")
    }

    assert tenant_tables, "no tenant-scoped tables found; is the database migrated?"
    for table in sorted(tenant_tables):
        assert flags[table] == (True, True), f"{table} must ENABLE and FORCE row level security"
        qual, with_check = policies.get(table, (None, None))
        assert qual and "get_current_tenant_id()" in qual, f"{table} lacks a tenant USING clause"
        assert with_check and "get_current_tenant_id()" in with_check, f"{table} lacks WITH CHECK"


@pytest.mark.parametrize(("role", "accepted"), [("sales_manager", True), ("superadmin", False), ("", False)])
async def test_users_role_accepts_only_known_roles(role: str, accepted: bool) -> None:
    assert POSTGRES_URL is not None
    tenant_id = uuid.uuid4()
    engine = create_async_engine(POSTGRES_URL)
    try:
        async with engine.connect() as conn:
            await conn.execute(
                text("SELECT set_config('app.current_tenant_id', :t, true)"), {"t": str(tenant_id)}
            )
            await conn.execute(
                text("INSERT INTO tenants (id, name, slug) VALUES (:id, 'Role check', :slug)"),
                {"id": tenant_id, "slug": f"role-{tenant_id.hex[:10]}"},
            )
            insert = conn.execute(
                text(
                    "INSERT INTO users (tenant_id, email, password_hash, full_name, role) "
                    "VALUES (:t, 'role@check.io', 'x', 'Role Check', :role)"
                ),
                {"t": tenant_id, "role": role},
            )
            if accepted:
                await insert
            else:
                with pytest.raises(IntegrityError, match="ck_users_role"):
                    await insert
            await conn.rollback()
    finally:
        await engine.dispose()


async def test_runtime_role_cannot_bypass_rls() -> None:
    rows = await _fetch(
        "SELECT rolname, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb FROM pg_roles "
        "WHERE rolname = current_user"
    )
    assert rows == [(APP_ROLE, False, False, False, False)]


@pytest.mark.skipif(not MIGRATION_URL, reason="TEST_MIGRATION_POSTGRES_URL not set")
async def test_bootstrap_rotates_runtime_password_and_restores_attributes() -> None:
    assert MIGRATION_URL is not None and POSTGRES_URL is not None
    original_password = os.environ["CRM_APP_DB_PASSWORD"]
    rotated = f"rotated-{uuid.uuid4().hex}"
    admin = await asyncpg.connect(_asyncpg_dsn(MIGRATION_URL))
    try:
        await admin.execute(f"ALTER ROLE {APP_ROLE} BYPASSRLS")
        assert await provision_app_role(admin, rotated) is False

        rotated_dsn = _asyncpg_dsn(POSTGRES_URL).replace(f":{original_password}@", f":{rotated}@", 1)
        app_conn = await asyncpg.connect(rotated_dsn)
        try:
            assert await app_conn.fetchval("SELECT rolbypassrls FROM pg_roles WHERE rolname = current_user") is False
        finally:
            await app_conn.close()
    finally:
        await provision_app_role(admin, original_password)
        await admin.close()
