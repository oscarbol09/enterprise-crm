"""
Isolation of the `tenants` table for the runtime role, checked against live PostgreSQL.

`tenants` has no tenant_id column, so the generic RLS invariant test does not cover it.
These tests pin what `crm_app` may do with it and run the real registration, login and
refresh code paths, which are the only ones that touch it before a tenant is bound.
Skipped when TEST_POSTGRES_URL is not set.
"""

import os
import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from src.core.database import set_tenant_rls_context
from src.models.entities import Tenant
from src.schemas.crm import LoginRequest, RegisterWorkspaceRequest
from src.services.auth_service import authenticate_user, register_workspace, rotate_refresh_token

POSTGRES_URL = os.getenv("TEST_POSTGRES_URL")
pytestmark = [
    pytest.mark.postgres,
    pytest.mark.skipif(not POSTGRES_URL, reason="TEST_POSTGRES_URL not set; run in PostgreSQL CI"),
]

PASSWORD = "Tenant-Isolation-9!"


@pytest.fixture
async def app_sessions() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    assert POSTGRES_URL is not None
    engine = create_async_engine(POSTGRES_URL)
    try:
        yield async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    finally:
        await engine.dispose()


async def _create_tenant(sessions: async_sessionmaker[AsyncSession], label: str) -> Tenant:
    tenant = Tenant(id=uuid.uuid4(), name=f"Isolation {label}", slug=f"iso-{label}-{uuid.uuid4().hex[:8]}")
    async with sessions() as s:
        await set_tenant_rls_context(s, tenant.id)
        s.add(tenant)
        await s.commit()
    return tenant


async def test_tenants_table_enforces_forced_rls(app_sessions: async_sessionmaker[AsyncSession]) -> None:
    async with app_sessions() as s:
        flags = (
            await s.execute(
                text("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = 'tenants'")
            )
        ).one()
    assert tuple(flags) == (True, True)


async def test_runtime_role_sees_only_the_bound_tenant(
    app_sessions: async_sessionmaker[AsyncSession],
) -> None:
    tenant_a = await _create_tenant(app_sessions, "a")
    tenant_b = await _create_tenant(app_sessions, "b")

    async with app_sessions() as s:
        assert list((await s.scalars(select(Tenant.id))).all()) == []

    async with app_sessions() as s:
        await set_tenant_rls_context(s, tenant_a.id)
        assert list((await s.scalars(select(Tenant.id))).all()) == [tenant_a.id]

        result = await s.execute(
            update(Tenant).where(Tenant.id == tenant_b.id).values(settings={"record_visibility_mode": "all"})
        )
        assert result.rowcount == 0  # type: ignore[attr-defined]


async def test_runtime_role_cannot_insert_a_tenant_for_another_context(
    app_sessions: async_sessionmaker[AsyncSession],
) -> None:
    async with app_sessions() as s:
        await set_tenant_rls_context(s, uuid.uuid4())
        s.add(Tenant(id=uuid.uuid4(), name="Forged", slug=f"iso-forged-{uuid.uuid4().hex[:8]}"))
        with pytest.raises(DBAPIError, match="row-level security"):
            await s.flush()


async def test_runtime_role_cannot_delete_tenants(app_sessions: async_sessionmaker[AsyncSession]) -> None:
    tenant = await _create_tenant(app_sessions, "del")
    async with app_sessions() as s:
        await set_tenant_rls_context(s, tenant.id)
        with pytest.raises(DBAPIError, match="permission denied"):
            await s.execute(text("DELETE FROM tenants WHERE id = :id"), {"id": tenant.id})


async def test_slug_lookup_resolves_without_a_bound_tenant(
    app_sessions: async_sessionmaker[AsyncSession],
) -> None:
    tenant = await _create_tenant(app_sessions, "slug")
    async with app_sessions() as s:
        row = (
            await s.execute(
                text("SELECT tenant_id, is_active FROM lookup_tenant_by_slug(:slug)"), {"slug": tenant.slug}
            )
        ).one()
        missing = (
            await s.execute(text("SELECT tenant_id FROM lookup_tenant_by_slug('iso-does-not-exist')"))
        ).all()
    assert tuple(row) == (tenant.id, True)
    assert missing == []


async def test_register_login_and_refresh_work_under_tenant_rls(
    app_sessions: async_sessionmaker[AsyncSession],
) -> None:
    suffix = uuid.uuid4().hex[:8]
    slug = f"iso-flow-{suffix}"
    email = f"owner-{suffix}@pgtenant.io"

    async with app_sessions() as s:
        registered = await register_workspace(
            s,
            RegisterWorkspaceRequest(
                tenant_name="Flow Tenant",
                tenant_slug=slug,
                admin_full_name="Flow Owner",
                admin_email=email,
                password=PASSWORD,
            ),
        )
        await s.commit()

    async with app_sessions() as s:
        by_slug = await authenticate_user(s, LoginRequest(email=email, password=PASSWORD, tenant_slug=slug))
        await s.commit()
    async with app_sessions() as s:
        by_email = await authenticate_user(s, LoginRequest(email=email, password=PASSWORD))
        await s.commit()
    async with app_sessions() as s:
        rotated = await rotate_refresh_token(s, by_email.refresh_token)
        await s.commit()

    for tokens in (registered, by_slug, by_email, rotated):
        assert tokens.access_token
        assert tokens.refresh_token
