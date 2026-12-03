"""
Record-visibility and role enforcement across every endpoint that exposes tenant data.

Scenario: workspace in `owner_only` mode with two sales reps. Rep A owns a contact, an account,
a deal and a task. Rep B must not be able to read or modify any of them through any route
(lists, sub-resources, analytics, exports, MCP tools), and role or status changes made by an
admin must apply to already-issued access tokens on the next request.
"""

import csv
import io
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from src.models.entities import AIProposal, User

from tests.conftest import create_role_user_and_login, register_and_login

SLUG = "visibility-matrix"


def _h(login: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {login['access_token']}"}


@pytest.fixture
async def world(client: AsyncClient, test_session_factory: async_sessionmaker[AsyncSession]) -> dict:
    admin = await register_and_login(client, slug=SLUG, email="admin@vm.io")
    tenant_id = uuid.UUID(admin["user"]["tenant_id"])
    rep_a = await create_role_user_and_login(client, test_session_factory, tenant_id, SLUG, "a@vm.io", "sales_rep")
    rep_b = await create_role_user_and_login(client, test_session_factory, tenant_id, SLUG, "b@vm.io", "sales_rep")
    viewer = await create_role_user_and_login(
        client, test_session_factory, tenant_id, SLUG, "ro@vm.io", "readonly"
    )
    ha = _h(rep_a)

    contact = (
        await client.post(
            "/api/v1/contacts",
            headers=ha,
            json={"first_name": "Secret", "last_name": "Lead", "email": "secret@client.io"},
        )
    ).json()
    account = (await client.post("/api/v1/accounts", headers=ha, json={"name": "Secret Corp"})).json()
    stages = (await client.get("/api/v1/deals/stages", headers=ha)).json()
    deal_resp = await client.post(
        "/api/v1/deals",
        headers=ha,
        json={
            "title": "Secret Deal",
            "stage_id": stages[0]["id"],
            "amount": "50000.00",
            "contact_id": contact["id"],
            "account_id": account["id"],
        },
    )
    assert deal_resp.status_code == 201, deal_resp.text
    task_resp = await client.post(
        "/api/v1/tasks",
        headers=ha,
        json={
            "title": "Secret follow-up",
            "due_date": (datetime.now(UTC) + timedelta(days=2)).isoformat(),
            "deal_id": deal_resp.json()["id"],
        },
    )
    assert task_resp.status_code == 201, task_resp.text

    cfg = await client.patch(
        "/api/v1/auth/workspace-settings",
        headers=_h(admin),
        json={"record_visibility_mode": "owner_only"},
    )
    assert cfg.status_code == 200, cfg.text

    return {
        "admin": admin,
        "rep_a": rep_a,
        "rep_b": rep_b,
        "viewer": viewer,
        "contact": contact,
        "account": account,
        "deal": deal_resp.json(),
        "task": task_resp.json(),
    }


@pytest.mark.parametrize(
    "path_template",
    [
        "/api/v1/deals/{deal}/playbook",
        "/api/v1/deals/{deal}/participants",
        "/api/v1/deals/{deal}/stage-history",
        "/api/v1/deals/{deal}/interactions",
    ],
)
async def test_deal_subresources_respect_owner_visibility(
    client: AsyncClient, world: dict, path_template: str
) -> None:
    path = path_template.format(deal=world["deal"]["id"])
    assert (await client.get(path, headers=_h(world["rep_b"]))).status_code in (403, 404)
    assert (await client.get(path, headers=_h(world["rep_a"]))).status_code == 200


async def test_tasks_are_scoped_and_not_editable_by_other_reps(client: AsyncClient, world: dict) -> None:
    listed = (await client.get("/api/v1/tasks", headers=_h(world["rep_b"]))).json()
    assert world["task"]["id"] not in {t["id"] for t in listed}

    hijack = await client.patch(
        f"/api/v1/tasks/{world['task']['id']}", headers=_h(world["rep_b"]), json={"status": "completed"}
    )
    assert hijack.status_code in (403, 404)

    own = (await client.get("/api/v1/tasks", headers=_h(world["rep_a"]))).json()
    assert world["task"]["id"] in {t["id"] for t in own}


async def test_tasks_cannot_attach_to_invisible_records_or_foreign_assignees(
    client: AsyncClient, world: dict
) -> None:
    due = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    on_foreign_deal = await client.post(
        "/api/v1/tasks",
        headers=_h(world["rep_b"]),
        json={"title": "Snoop", "due_date": due, "deal_id": world["deal"]["id"]},
    )
    assert on_foreign_deal.status_code in (403, 404)

    unknown_assignee = await client.post(
        "/api/v1/tasks",
        headers=_h(world["rep_b"]),
        json={"title": "Ghost", "due_date": due, "assigned_to": str(uuid.uuid4())},
    )
    assert unknown_assignee.status_code in (404, 422)


@pytest.mark.parametrize("entity", ["contacts", "deals", "accounts"])
async def test_csv_export_is_scoped_and_denied_to_readonly(
    client: AsyncClient, world: dict, entity: str
) -> None:
    secret_ids = {world["contact"]["id"], world["deal"]["id"], world["account"]["id"]}

    rep_b_export = await client.get(f"/api/v1/data/export/{entity}", headers=_h(world["rep_b"]))
    assert rep_b_export.status_code == 200
    exported_ids = {row["id"] for row in csv.DictReader(io.StringIO(rep_b_export.text))}
    assert exported_ids.isdisjoint(secret_ids)

    admin_export = await client.get(f"/api/v1/data/export/{entity}", headers=_h(world["admin"]))
    assert {row["id"] for row in csv.DictReader(io.StringIO(admin_export.text))} & secret_ids

    viewer_export = await client.get(f"/api/v1/data/export/{entity}", headers=_h(world["viewer"]))
    assert viewer_export.status_code == 403


async def test_analytics_only_aggregate_visible_records(client: AsyncClient, world: dict) -> None:
    hb = _h(world["rep_b"])
    forecast = (await client.get("/api/v1/analytics/forecast", headers=hb)).json()
    assert forecast["open_deals_count"] == 0
    assert forecast["open_pipeline_usd"] in ("0", "0.00", 0)

    attribution = (await client.get("/api/v1/analytics/attribution", headers=hb)).json()
    assert attribution["total_leads"] == 0

    funnel = await client.get("/api/v1/analytics/funnel", headers=hb)
    assert funnel.status_code == 200

    admin_forecast = (await client.get("/api/v1/analytics/forecast", headers=_h(world["admin"]))).json()
    assert admin_forecast["open_deals_count"] == 1


async def test_pipeline_snapshot_capture_requires_manager(client: AsyncClient, world: dict) -> None:
    rep = await client.post("/api/v1/analytics/snapshots", headers=_h(world["rep_b"]), json={})
    assert rep.status_code == 403
    admin = await client.post("/api/v1/analytics/snapshots", headers=_h(world["admin"]), json={})
    assert admin.status_code == 201


async def test_mcp_tools_respect_owner_visibility(client: AsyncClient, world: dict) -> None:
    hb = _h(world["rep_b"])
    search = await client.post(
        "/api/v1/mcp/execute",
        headers=hb,
        json={"tool_name": "crm_search_contacts", "arguments": {"query": "Secret"}},
    )
    assert search.json()["results"] == []

    timeline = await client.post(
        "/api/v1/mcp/execute",
        headers=hb,
        json={"tool_name": "crm_get_interaction_timeline", "arguments": {"contact_id": world["contact"]["id"]}},
    )
    assert timeline.json()["status"] == "error"

    stage = await client.post(
        "/api/v1/mcp/execute",
        headers=hb,
        json={
            "tool_name": "crm_update_deal_stage",
            "arguments": {
                "deal_id": world["deal"]["id"],
                "target_stage_name": "Qualified",
                "justification": "probe",
            },
        },
    )
    assert stage.json()["status"] == "error"


async def test_role_and_status_changes_apply_to_issued_tokens(
    client: AsyncClient, world: dict, test_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    hb = _h(world["rep_b"])
    rep_b_id = uuid.UUID(world["rep_b"]["user"]["id"])
    new_contact = {"first_name": "Allowed", "last_name": "Before", "email": "allowed@client.io"}
    assert (await client.post("/api/v1/contacts", headers=hb, json=new_contact)).status_code == 201

    async with test_session_factory() as session:
        user = await session.scalar(select(User).where(User.id == rep_b_id))
        assert user is not None
        user.role = "readonly"
        await session.commit()

    demoted = await client.post(
        "/api/v1/contacts",
        headers=hb,
        json={"first_name": "Blocked", "last_name": "After", "email": "blocked@client.io"},
    )
    assert demoted.status_code == 403

    async with test_session_factory() as session:
        user = await session.scalar(select(User).where(User.id == rep_b_id))
        assert user is not None
        user.is_active = False
        await session.commit()

    assert (await client.get("/api/v1/contacts", headers=hb)).status_code == 401


async def test_ai_copilot_respects_owner_visibility(client: AsyncClient, world: dict) -> None:
    hb = _h(world["rep_b"])
    search = await client.post(
        "/api/v1/ai/copilot/semantic-search", headers=hb, json={"query": "Secret Lead", "limit": 10}
    )
    assert search.status_code == 200
    assert world["contact"]["id"] not in {r["entity_id"] for r in search.json()["results"]}

    own = await client.post(
        "/api/v1/ai/copilot/semantic-search", headers=_h(world["rep_a"]), json={"query": "Secret Lead", "limit": 10}
    )
    assert world["contact"]["id"] in {r["entity_id"] for r in own.json()["results"]}

    summarize = await client.post(
        "/api/v1/ai/copilot/summarize-interaction",
        headers=hb,
        json={
            "contact_id": world["contact"]["id"],
            "raw_notes_or_transcript": "Probe for another rep's account details.",
        },
    )
    assert summarize.status_code == 403


async def test_affiliations_respect_owner_visibility(client: AsyncClient, world: dict) -> None:
    ha = _h(world["rep_a"])
    hb = _h(world["rep_b"])

    # Rep A attaches their own contact to their own account
    own_aff = await client.post(
        f"/api/v1/accounts/{world['account']['id']}/affiliations",
        headers=ha,
        json={"contact_id": world["contact"]["id"], "role_title": "VP Sales", "is_primary": True},
    )
    assert own_aff.status_code == 201, own_aff.text

    # Rep B cannot read Rep A's contact or account affiliations
    assert (await client.get(f"/api/v1/contacts/{world['contact']['id']}/affiliations", headers=hb)).status_code in (
        403,
        404,
    )
    assert (await client.get(f"/api/v1/accounts/{world['account']['id']}/affiliations", headers=hb)).status_code in (
        403,
        404,
    )

    # Rep B cannot attach a contact to Rep A's account
    rep_b_contact = (
        await client.post(
            "/api/v1/contacts",
            headers=hb,
            json={"first_name": "B", "last_name": "Lead", "email": "b-aff@client.io"},
        )
    ).json()
    attach_to_foreign_acc = await client.post(
        f"/api/v1/accounts/{world['account']['id']}/affiliations",
        headers=hb,
        json={"contact_id": rep_b_contact["id"], "role_title": "Spy"},
    )
    assert attach_to_foreign_acc.status_code in (403, 404)

    # Rep B cannot attach Rep A's secret contact to Rep B's own account
    rep_b_acc = (await client.post("/api/v1/accounts", headers=hb, json={"name": "Rep B Corp"})).json()
    attach_foreign_contact = await client.post(
        f"/api/v1/accounts/{rep_b_acc['id']}/affiliations",
        headers=hb,
        json={"contact_id": world["contact"]["id"], "role_title": "Spy"},
    )
    assert attach_foreign_contact.status_code in (403, 404)


async def test_ai_proposals_list_respects_owner_visibility(
    client: AsyncClient, world: dict, test_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    hb = _h(world["rep_b"])
    stages = (await client.get("/api/v1/deals/stages", headers=hb)).json()
    rep_b_deal = (
        await client.post(
            "/api/v1/deals",
            headers=hb,
            json={"title": "Rep B Deal", "stage_id": stages[0]["id"], "amount": "12000.00"},
        )
    ).json()

    tenant_id = uuid.UUID(world["admin"]["user"]["tenant_id"])
    prop_a_id = uuid.uuid4()
    prop_b_id = uuid.uuid4()
    async with test_session_factory() as session:
        session.add_all(
            [
                AIProposal(
                    id=prop_a_id,
                    tenant_id=tenant_id,
                    agent_name="deal_copilot",
                    action_type="schedule_followup",
                    target_entity_type="deal",
                    target_entity_id=uuid.UUID(world["deal"]["id"]),
                    proposed_payload={"summary": "Secret follow-up"},
                    reasoning_summary="Secret deal reasoning",
                    status="pending_review",
                ),
                AIProposal(
                    id=prop_b_id,
                    tenant_id=tenant_id,
                    agent_name="deal_copilot",
                    action_type="schedule_followup",
                    target_entity_type="deal",
                    target_entity_id=uuid.UUID(rep_b_deal["id"]),
                    proposed_payload={"summary": "Own follow-up"},
                    reasoning_summary="Own deal reasoning",
                    status="pending_review",
                ),
            ]
        )
        await session.commit()

    rep_b_list = await client.get("/api/v1/ai/proposals", headers=hb)
    assert rep_b_list.status_code == 200
    rep_b_ids = {p["id"] for p in rep_b_list.json()}
    assert str(prop_b_id) in rep_b_ids
    assert str(prop_a_id) not in rep_b_ids

    admin_list = await client.get("/api/v1/ai/proposals", headers=_h(world["admin"]))
    assert {str(prop_a_id), str(prop_b_id)} <= {p["id"] for p in admin_list.json()}
