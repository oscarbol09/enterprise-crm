"""
Slice 1.4 TDD Tests:
- Contacts support `lead_status` (default 'new', valid transitions, 422 on invalid values, GET filter).
- `POST /api/v1/contacts/{id}/qualify` atomically converts a lead into a Deal (+ optional Account + DealParticipant + DealStageHistory),
  rejects double-qualification with 409 (`LEAD_ALREADY_QUALIFIED`), rolls back on stage-gate validation errors,
  and enforces `owner_only` RBAC visibility.
"""

import re

from httpx import AsyncClient
from sqlalchemy import text
from src.services.mailer_service import InMemoryEmailSender, set_email_sender

from tests.conftest import register_and_login


async def test_lead_status_lifecycle_filter_and_validation(client: AsyncClient) -> None:
    admin = await register_and_login(client, slug="lead-filter", email="admin@leadfilter.io")
    headers = {"Authorization": f"Bearer {admin['access_token']}"}

    # 1. Default lead_status is 'new' and lifecycle_stage is 'lead'
    c1 = await client.post(
        "/api/v1/contacts",
        headers=headers,
        json={"first_name": "Lucia", "last_name": "Gomez", "email": "lucia@leadfilter.io"},
    )
    assert c1.status_code == 201, c1.text
    assert c1.json()["lead_status"] == "new"
    assert c1.json()["lifecycle_stage"] == "lead"

    c2 = await client.post(
        "/api/v1/contacts",
        headers=headers,
        json={
            "first_name": "Mateo",
            "last_name": "Rivas",
            "lead_status": "attempting",
            "lifecycle_stage": "marketing_qualified",
        },
    )
    assert c2.status_code == 201, c2.text
    assert c2.json()["lead_status"] == "attempting"

    # 2. Invalid lead_status or lifecycle_stage rejected with 422
    bad_status = await client.post(
        "/api/v1/contacts",
        headers=headers,
        json={"first_name": "Bad", "last_name": "Status", "lead_status": "bogus_status"},
    )
    assert bad_status.status_code == 422
    assert bad_status.json()["error_code"] == "VALIDATION_ERROR"

    bad_stage = await client.patch(
        f"/api/v1/contacts/{c1.json()['id']}",
        headers=headers,
        json={"lifecycle_stage": "not_a_stage"},
    )
    assert bad_stage.status_code == 422
    assert bad_stage.json()["error_code"] == "VALIDATION_ERROR"

    null_first_name = await client.patch(
        f"/api/v1/contacts/{c1.json()['id']}",
        headers=headers,
        json={"first_name": None},
    )
    assert null_first_name.status_code == 422
    assert null_first_name.json()["error_code"] == "VALIDATION_ERROR"

    missing_acc = await client.patch(
        f"/api/v1/contacts/{c1.json()['id']}",
        headers=headers,
        json={"account_id": "00000000-0000-0000-0000-000000000099"},
    )
    assert missing_acc.status_code == 404
    assert missing_acc.json()["error_code"] == "RESOURCE_NOT_FOUND"

    # 3. Valid status updates & filtering via ?lead_status=...
    for next_status in ("connected", "unqualified"):
        patch_resp = await client.patch(
            f"/api/v1/contacts/{c1.json()['id']}",
            headers=headers,
            json={"lead_status": next_status},
        )
        assert patch_resp.status_code == 200, patch_resp.text
        assert patch_resp.json()["lead_status"] == next_status

    filtered = await client.get(
        "/api/v1/contacts",
        headers=headers,
        params={"lead_status": "attempting"},
    )
    assert filtered.status_code == 200, filtered.text
    ids = [item["id"] for item in filtered.json()]
    assert c2.json()["id"] in ids
    assert c1.json()["id"] not in ids


async def test_qualify_lead_atomic_conversion_double_qualify_and_stage_gate_rollback(
    client: AsyncClient,
    test_session_factory,
) -> None:
    admin = await register_and_login(client, slug="lead-qualify", email="admin@leadqualify.io")
    headers = {"Authorization": f"Bearer {admin['access_token']}"}

    # Bootstrap pipeline stages and define a stage-gated custom field on deals at stage position 2
    stages_resp = await client.post("/api/v1/deals/pipelines/bootstrap", headers=headers)
    assert stages_resp.status_code == 201, stages_resp.text
    stages = stages_resp.json()
    stage_pos2 = next(s for s in stages if s["position"] == 2)

    cf_resp = await client.post(
        "/api/v1/custom-fields",
        headers=headers,
        json={
            "entity_type": "deal",
            "field_key": "budget_confirmed",
            "label": "Budget Confirmed",
            "field_type": "boolean",
            "is_required": True,
            "min_stage_position": 2,
        },
    )
    assert cf_resp.status_code == 201, cf_resp.text

    lead_resp = await client.post(
        "/api/v1/contacts",
        headers=headers,
        json={
            "first_name": "Elena",
            "last_name": "Vargas",
            "email": "elena@acme-target.io",
            "lead_status": "connected",
            "source_channel": "inbound",
        },
    )
    assert lead_resp.status_code == 201, lead_resp.text
    lead_id = lead_resp.json()["id"]

    # 1. Qualify into stage 2 WITHOUT required stage-gate custom field -> 422 and FULL rollback
    failed_qualify = await client.post(
        f"/api/v1/contacts/{lead_id}/qualify",
        headers=headers,
        json={
            "deal_title": "Acme Target Enterprise License",
            "amount": "24000.00",
            "currency": "USD",
            "stage_id": stage_pos2["id"],
            "account_name": "Acme Target Corp",
            "account_industry": "SaaS",
        },
    )
    assert failed_qualify.status_code == 422, failed_qualify.text
    assert failed_qualify.json()["error_code"] == "STAGE_GATE_REQUIRED"

    # Verify contact stayed connected/lead and neither Account nor Deal was persisted
    after_fail_contact = await client.get(f"/api/v1/contacts/{lead_id}", headers=headers)
    assert after_fail_contact.status_code == 200
    assert after_fail_contact.json()["lead_status"] == "connected"
    assert after_fail_contact.json()["lifecycle_stage"] == "lead"
    assert after_fail_contact.json()["account_id"] is None

    accounts_after_fail = await client.get("/api/v1/accounts", headers=headers)
    assert accounts_after_fail.status_code == 200
    assert all(a["name"] != "Acme Target Corp" for a in accounts_after_fail.json())

    deals_after_fail = await client.get("/api/v1/deals", headers=headers)
    assert deals_after_fail.status_code == 200
    assert len(deals_after_fail.json()) == 0

    # 2. Retry qualification WITH required stage-gate field -> 201, atomic Account + Deal + Participant + History
    ok_qualify = await client.post(
        f"/api/v1/contacts/{lead_id}/qualify",
        headers=headers,
        json={
            "deal_title": "Acme Target Enterprise License",
            "amount": "24000.00",
            "currency": "USD",
            "stage_id": stage_pos2["id"],
            "account_name": "Acme Target Corp",
            "account_industry": "SaaS",
            "deal_metadata": {"budget_confirmed": True},
        },
    )
    assert ok_qualify.status_code == 201, ok_qualify.text
    payload = ok_qualify.json()
    assert payload["contact"]["lead_status"] == "qualified"
    assert payload["contact"]["lifecycle_stage"] == "sales_qualified"
    assert payload["account"]["name"] == "Acme Target Corp"
    assert payload["contact"]["account_id"] == payload["account"]["id"]
    assert payload["deal"]["title"] == "Acme Target Enterprise License"
    assert payload["deal"]["contact_id"] == lead_id
    assert payload["deal"]["account_id"] == payload["account"]["id"]
    assert payload["deal"]["stage_id"] == stage_pos2["id"]
    assert payload["deal"]["source_channel"] == "inbound"

    # Verify DealStageHistory and DealParticipant exist in DB
    deal_id = payload["deal"]["id"]
    async with test_session_factory() as session:
        did = deal_id.replace("-", "") if session.bind.dialect.name == "sqlite" else deal_id
        hist_count = (
            await session.execute(
                text("SELECT COUNT(*) FROM deal_stage_history WHERE deal_id = :did"),
                {"did": did},
            )
        ).scalar_one()
    assert hist_count == 1

    part_resp = await client.get(f"/api/v1/deals/{deal_id}/participants", headers=headers)
    assert part_resp.status_code == 200, part_resp.text
    assert any(p["contact_id"] == lead_id and p["is_primary"] is True for p in part_resp.json())

    # 3. Double-qualify blocked with 409 LEAD_ALREADY_QUALIFIED
    dup_qualify = await client.post(
        f"/api/v1/contacts/{lead_id}/qualify",
        headers=headers,
        json={
            "deal_title": "Duplicate Opportunity",
            "amount": "5000.00",
        },
    )
    assert dup_qualify.status_code == 409, dup_qualify.text
    assert dup_qualify.json()["error_code"] == "LEAD_ALREADY_QUALIFIED"


async def test_qualify_lead_enforces_owner_only_rbac(client: AsyncClient) -> None:
    sender = InMemoryEmailSender()
    set_email_sender(sender)
    try:
        admin = await register_and_login(client, slug="lead-rbac", email="admin@leadrbac.io")
        admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}

        # Enable owner_only visibility on tenant
        pol_resp = await client.patch(
            "/api/v1/auth/workspace-settings",
            headers=admin_headers,
            json={"record_visibility_mode": "owner_only"},
        )
        assert pol_resp.status_code == 200, pol_resp.text

        # Invite rep B
        inv_resp = await client.post(
            "/api/v1/users/invite",
            headers=admin_headers,
            json={"email": "repb@leadrbac.io", "full_name": "Rep B", "role": "sales_rep"},
        )
        assert inv_resp.status_code == 201, inv_resp.text
        match = re.search(r"token=([A-Za-z0-9_-]+)", sender.sent[-1].text_body)
        assert match is not None
        invite_token = match.group(1)

        accept_resp = await client.post(
            "/api/v1/auth/accept-invite",
            json={
                "token": invite_token,
                "full_name": "Rep B",
                "password": "StrongRepPassword!99",
            },
        )
        assert accept_resp.status_code == 201, accept_resp.text
        rep_headers = {"Authorization": f"Bearer {accept_resp.json()['access_token']}"}

        # Admin creates a lead owned by admin
        admin_lead = await client.post(
            "/api/v1/contacts",
            headers=admin_headers,
            json={"first_name": "Private", "last_name": "Lead"},
        )
        assert admin_lead.status_code == 201, admin_lead.text

        # Rep B tries to qualify Admin's lead -> 403 RBAC_FORBIDDEN
        forbidden = await client.post(
            f"/api/v1/contacts/{admin_lead.json()['id']}/qualify",
            headers=rep_headers,
            json={"deal_title": "Stolen Lead Deal", "amount": "1000.00"},
        )
        assert forbidden.status_code == 403, forbidden.text
        assert forbidden.json()["error_code"] == "RBAC_FORBIDDEN"
    finally:
        set_email_sender(None)
