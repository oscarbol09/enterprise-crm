"""
Slice 1.3 TDD Tests:
- Teams CRUD and user team assignment.
- Email invitations via EmailSender seam, single-use accept-invite, and privilege-escalation guard.
- User role/team updates, immediate session revocation on deactivation, and last-admin protection.
- Anti-enumeration forgot-password + single-use password reset + per-user locale preference.
"""

import re
import uuid

from httpx import AsyncClient
from src.services.mailer_service import InMemoryEmailSender, set_email_sender

from tests.conftest import register_and_login


def _extract_token(body: str) -> str:
    match = re.search(r"token=([A-Za-z0-9_-]+)", body)
    assert match is not None, f"No token found in email body: {body}"
    return match.group(1)


async def test_teams_invitations_user_lifecycle_and_last_admin_guard(client: AsyncClient) -> None:
    mailer = InMemoryEmailSender()
    set_email_sender(mailer)
    try:
        admin = await register_and_login(client, slug="team-corp", email="admin@teamcorp.io")
        ah = {"Authorization": f"Bearer {admin['access_token']}"}

        # 1. Create team + conflict on duplicate name
        t_resp = await client.post(
            "/api/v1/teams",
            headers=ah,
            json={"name": "LATAM Enterprise", "description": "Colombia & Mexico reps"},
        )
        assert t_resp.status_code == 201, t_resp.text
        team_id = t_resp.json()["id"]

        dup_team = await client.post("/api/v1/teams", headers=ah, json={"name": "LATAM Enterprise"})
        assert dup_team.status_code == 409
        assert dup_team.json()["error_code"] == "TEAM_NAME_CONFLICT"

        # 2. Invite sales_rep assigned to team
        inv = await client.post(
            "/api/v1/users/invite",
            headers=ah,
            json={
                "email": "rep.nuevo@teamcorp.io",
                "full_name": "Carlos Rep",
                "role": "sales_rep",
                "team_id": team_id,
            },
        )
        assert inv.status_code == 201, inv.text
        assert "token" not in inv.json()
        assert len(mailer.sent) == 1
        invite_token = _extract_token(mailer.sent[0].text_body)

        # 3. Accept invite -> signs in + single-use token
        acc = await client.post(
            "/api/v1/auth/accept-invite",
            json={"token": invite_token, "password": "RepPassword123!", "locale": "en"},
        )
        assert acc.status_code == 201, acc.text
        rep_data = acc.json()
        assert rep_data["user"]["role"] == "sales_rep"
        assert rep_data["user"]["team_id"] == team_id
        assert rep_data["user"]["locale"] == "en"
        rep_id = rep_data["user"]["id"]
        rh = {"Authorization": f"Bearer {rep_data['access_token']}"}

        reuse = await client.post(
            "/api/v1/auth/accept-invite",
            json={"token": invite_token, "password": "OtherPassword123!"},
        )
        assert reuse.status_code == 400
        assert reuse.json()["error_code"] == "AUTH_INVALID_INVITATION"

        # 4. Rep updates locale preference -> persists in /auth/me
        pref = await client.patch("/api/v1/auth/me/preferences", headers=rh, json={"locale": "es"})
        assert pref.status_code == 200
        assert pref.json()["locale"] == "es"

        # 5. Last-admin guard: admin cannot demote or deactivate themselves as the sole active admin
        demote_self = await client.patch(
            f"/api/v1/users/{admin['user']['id']}",
            headers=ah,
            json={"role": "sales_rep"},
        )
        assert demote_self.status_code == 409
        assert demote_self.json()["error_code"] == "LAST_ADMIN_PROTECTED"

        deactivate_self = await client.patch(
            f"/api/v1/users/{admin['user']['id']}",
            headers=ah,
            json={"is_active": False},
        )
        assert deactivate_self.status_code == 409
        assert deactivate_self.json()["error_code"] == "LAST_ADMIN_PROTECTED"

        # 6. Admin promotes rep -> sales_manager; sales_manager cannot invite an admin
        promote = await client.patch(
            f"/api/v1/users/{rep_id}",
            headers=ah,
            json={"role": "sales_manager"},
        )
        assert promote.status_code == 200
        assert promote.json()["role"] == "sales_manager"

        mgr_invite_admin = await client.post(
            "/api/v1/users/invite",
            headers=rh,
            json={"email": "rogue@teamcorp.io", "full_name": "Rogue", "role": "admin"},
        )
        assert mgr_invite_admin.status_code == 403
        assert mgr_invite_admin.json()["error_code"] == "RBAC_FORBIDDEN"

        # 7. Deactivate user -> revokes active access + refresh tokens immediately
        deact = await client.patch(
            f"/api/v1/users/{rep_id}",
            headers=ah,
            json={"is_active": False},
        )
        assert deact.status_code == 200
        assert deact.json()["is_active"] is False

        assert (await client.get("/api/v1/contacts", headers=rh)).status_code == 401
        refresh_after = await client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": rep_data["refresh_token"]},
        )
        assert refresh_after.status_code == 401

        # 8. Deleting team clears team_id on assigned users cleanly
        del_team = await client.delete(f"/api/v1/teams/{team_id}", headers=ah)
        assert del_team.status_code == 204
        users_list = (await client.get("/api/v1/users", headers=ah)).json()
        assert next(u for u in users_list if u["id"] == rep_id)["team_id"] is None
    finally:
        set_email_sender(None)


async def test_forgot_and_reset_password_flow(client: AsyncClient) -> None:
    mailer = InMemoryEmailSender()
    set_email_sender(mailer)
    try:
        admin = await register_and_login(client, slug="reset-corp", email="owner@resetcorp.io")

        # Unknown email returns uniform 202 without sending mail (anti-enumeration)
        unknown = await client.post(
            "/api/v1/auth/forgot-password",
            json={"email": f"nobody-{uuid.uuid4().hex[:6]}@resetcorp.io", "tenant_slug": "reset-corp"},
        )
        assert unknown.status_code == 202
        assert len(mailer.sent) == 0

        # Known email sends reset link
        known = await client.post(
            "/api/v1/auth/forgot-password",
            json={"email": "owner@resetcorp.io", "tenant_slug": "reset-corp"},
        )
        assert known.status_code == 202
        assert len(mailer.sent) == 1
        reset_token = _extract_token(mailer.sent[0].text_body)

        # Reset password updates hash & revokes old refresh token
        reset = await client.post(
            "/api/v1/auth/reset-password",
            json={"token": reset_token, "new_password": "NewStrongPassword9!"},
        )
        assert reset.status_code == 200

        # Old refresh token must be revoked
        old_refresh = await client.post(
            "/api/v1/auth/refresh",
            json={"refresh_token": admin["refresh_token"]},
        )
        assert old_refresh.status_code == 401

        # Reusing reset token must fail
        reuse_reset = await client.post(
            "/api/v1/auth/reset-password",
            json={"token": reset_token, "new_password": "AnotherPassword9!"},
        )
        assert reuse_reset.status_code == 400
        assert reuse_reset.json()["error_code"] == "AUTH_INVALID_RESET_TOKEN"

        # Old password rejected, new password accepted
        old_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "owner@resetcorp.io", "password": "Password123!", "tenant_slug": "reset-corp"},
        )
        assert old_login.status_code == 401

        new_login = await client.post(
            "/api/v1/auth/login",
            json={"email": "owner@resetcorp.io", "password": "NewStrongPassword9!", "tenant_slug": "reset-corp"},
        )
        assert new_login.status_code == 200
    finally:
        set_email_sender(None)
