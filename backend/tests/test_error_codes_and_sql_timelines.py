"""
Slice 1.1 TDD Tests:
1. Stable `error_code` alongside `detail` across HTTP, domain, validation, stage-gate, and rate-limit errors.
2. SQL-level keyset pagination (`LIMIT` in SQL) on contact and account roll-up interaction timelines.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from src.models.entities import Interaction

from tests.conftest import create_role_user_and_login, register_and_login


async def test_api_errors_include_stable_error_code_alongside_detail(
    client: AsyncClient, test_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    admin = await register_and_login(client, slug="err-corp", email="admin@err.io")
    headers = {"Authorization": f"Bearer {admin['access_token']}"}
    tenant_id = uuid.UUID(admin["user"]["tenant_id"])

    # 409 workspace conflict
    dup_ws = await client.post(
        "/api/v1/auth/register",
        json={
            "tenant_name": "Err Corp Dup",
            "tenant_slug": "err-corp",
            "admin_full_name": "Admin",
            "admin_email": "other@err.io",
            "password": "Password123!",
        },
    )
    assert dup_ws.status_code == 409
    assert dup_ws.json()["error_code"] == "AUTH_WORKSPACE_CONFLICT"
    assert "detail" in dup_ws.json()

    # 401 invalid credentials
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@err.io", "password": "WrongPassword!", "tenant_slug": "err-corp"},
    )
    assert bad_login.status_code == 401
    assert bad_login.json()["error_code"] == "AUTH_INVALID_CREDENTIALS"
    assert "detail" in bad_login.json()

    # 422 Pydantic validation error
    bad_schema = await client.post(
        "/api/v1/contacts",
        headers=headers,
        json={"first_name": "", "last_name": "X", "email": "not-an-email"},
    )
    assert bad_schema.status_code == 422
    assert bad_schema.json()["error_code"] == "VALIDATION_ERROR"
    assert "detail" in bad_schema.json()
    assert isinstance(bad_schema.json().get("errors"), list)

    # 409 duplicate contact email
    c_payload = {"first_name": "Ada", "last_name": "Lovelace", "email": "ada@err.io"}
    assert (await client.post("/api/v1/contacts", headers=headers, json=c_payload)).status_code == 201
    dup_contact = await client.post("/api/v1/contacts", headers=headers, json=c_payload)
    assert dup_contact.status_code == 409
    assert dup_contact.json()["error_code"] == "CONTACT_EMAIL_CONFLICT"
    assert "detail" in dup_contact.json()

    # 404 missing resource
    missing = await client.get(f"/api/v1/contacts/{uuid.uuid4()}", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["error_code"] == "RESOURCE_NOT_FOUND"
    assert "detail" in missing.json()

    # 403 RBAC forbidden for readonly user creating a contact
    ro = await create_role_user_and_login(
        client, test_session_factory, tenant_id, "err-corp", "ro@err.io", "readonly"
    )
    forbidden = await client.post(
        "/api/v1/contacts",
        headers={"Authorization": f"Bearer {ro['access_token']}"},
        json={"first_name": "Blocked", "last_name": "User", "email": "blocked@err.io"},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error_code"] == "RBAC_FORBIDDEN"
    assert "detail" in forbidden.json()

    # 422 stage gate preserves X-Stage-Gate-Fields header and returns STAGE_GATE_REQUIRED
    cf_resp = await client.post(
        "/api/v1/custom-fields",
        headers=headers,
        json={
            "entity_type": "deal",
            "field_key": "tax_id",
            "label": "NIT",
            "field_type": "text",
            "is_required": False,
            "min_stage_position": 2,
        },
    )
    assert cf_resp.status_code == 201
    stages = (await client.get("/api/v1/deals/stages", headers=headers)).json()
    deal = (
        await client.post(
            "/api/v1/deals",
            headers=headers,
            json={"title": "Gate Deal", "stage_id": stages[0]["id"], "amount": "1000.00"},
        )
    ).json()
    gate = await client.post(
        f"/api/v1/deals/{deal['id']}/move-stage",
        headers=headers,
        json={"new_stage_id": stages[1]["id"]},
    )
    assert gate.status_code == 422
    assert gate.json()["error_code"] == "STAGE_GATE_REQUIRED"
    assert "X-Stage-Gate-Fields" in gate.headers

    # 429 rate limit preserves Retry-After and returns RATE_LIMIT_EXCEEDED
    for i in range(11):
        res = await client.post(
            "/api/v1/auth/login",
            json={"email": "admin@err.io", "password": f"bad-{i}", "tenant_slug": "err-corp"},
        )
    assert res.status_code == 429
    assert res.json()["error_code"] == "RATE_LIMIT_EXCEEDED"
    assert "Retry-After" in res.headers


@pytest.mark.asyncio
async def test_timelines_paginate_in_sql_with_limit(
    client: AsyncClient, test_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    admin = await register_and_login(client, slug="sql-tl", email="admin@sqltl.io")
    headers = {"Authorization": f"Bearer {admin['access_token']}"}
    tenant_id = uuid.UUID(admin["user"]["tenant_id"])
    user_id = uuid.UUID(admin["user"]["id"])

    acc = (await client.post("/api/v1/accounts", headers=headers, json={"name": "Timeline Corp"})).json()
    contact = (
        await client.post(
            "/api/v1/contacts",
            headers=headers,
            json={
                "first_name": "Luis",
                "last_name": "Paz",
                "email": "luis@sqltl.io",
                "account_id": acc["id"],
            },
        )
    ).json()

    base_ts = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
    async with test_session_factory() as session:
        # Include ties on occurred_at to exercise deterministic (occurred_at DESC, id DESC) keyset tie-breaking
        for i in range(5):
            ts = base_ts + timedelta(minutes=i // 2)
            session.add(
                Interaction(
                    id=uuid.uuid4(),
                    tenant_id=tenant_id,
                    account_id=uuid.UUID(acc["id"]),
                    contact_id=uuid.UUID(contact["id"]),
                    user_id=user_id,
                    type="note",
                    subject=f"Note {i}",
                    content_body=f"Body {i}",
                    occurred_at=ts,
                )
            )
        await session.commit()

    executed_sql: list[str] = []
    async with test_session_factory() as probe_session:
        sync_engine = probe_session.get_bind()

    def _capture(conn, cursor, statement, parameters, context, executemany):
        executed_sql.append(statement)

    event.listen(sync_engine, "before_cursor_execute", _capture)
    try:
        collected_ids: list[str] = []
        cursor_token: str | None = None
        for _ in range(5):
            url = f"/api/v1/contacts/{contact['id']}/timeline?limit=2"
            if cursor_token:
                url += f"&cursor={cursor_token}"
            page_resp = await client.get(url, headers=headers)
            assert page_resp.status_code == 200
            body = page_resp.json()
            collected_ids.extend(item["id"] for item in body["items"])
            cursor_token = body["next_cursor"]
            if cursor_token is None:
                break

        assert len(collected_ids) == 5
        assert len(set(collected_ids)) == 5

        interaction_queries = [sql for sql in executed_sql if "FROM interactions" in sql]
        assert interaction_queries
        assert all("LIMIT" in sql.upper() for sql in interaction_queries)

        executed_sql.clear()
        acc_p1 = await client.get(f"/api/v1/accounts/{acc['id']}/timeline?limit=2", headers=headers)
        assert acc_p1.status_code == 200
        assert len(acc_p1.json()["items"]) == 2
        assert acc_p1.json()["next_cursor"] is not None
        acc_p2 = await client.get(
            f"/api/v1/accounts/{acc['id']}/timeline?limit=2&cursor={acc_p1.json()['next_cursor']}",
            headers=headers,
        )
        assert acc_p2.status_code == 200
        assert len(acc_p2.json()["items"]) == 2
        acc_queries = [sql for sql in executed_sql if "FROM interactions" in sql]
        assert acc_queries
        assert all("LIMIT" in sql.upper() for sql in acc_queries)
    finally:
        event.remove(sync_engine, "before_cursor_execute", _capture)
