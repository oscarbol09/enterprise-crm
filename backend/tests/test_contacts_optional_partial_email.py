"""
Slice 1.2 TDD Tests:
- Contact email is optional (nullable).
- Active contact emails are stored lowercase and enforced case-insensitively unique per tenant.
- Soft-deleted and merged contacts do not block creating a new contact with the same email.
"""

from httpx import AsyncClient

from tests.conftest import register_and_login


async def test_contact_optional_email_and_partial_uniqueness(client: AsyncClient) -> None:
    admin = await register_and_login(client, slug="opt-email", email="admin@optemail.io")
    headers = {"Authorization": f"Bearer {admin['access_token']}"}

    # 1. Multiple contacts without email can coexist
    c1 = await client.post(
        "/api/v1/contacts",
        headers=headers,
        json={"first_name": "Sin", "last_name": "Correo Uno"},
    )
    assert c1.status_code == 201, c1.text
    assert c1.json()["email"] is None

    c2 = await client.post(
        "/api/v1/contacts",
        headers=headers,
        json={"first_name": "Sin", "last_name": "Correo Dos", "email": None},
    )
    assert c2.status_code == 201, c2.text
    assert c2.json()["email"] is None

    # 2. Email stored lowercase; case-insensitive duplicate active contact rejected with 409
    c3 = await client.post(
        "/api/v1/contacts",
        headers=headers,
        json={"first_name": "Maria", "last_name": "Lopez", "email": "Maria.Lopez@Acme.IO"},
    )
    assert c3.status_code == 201, c3.text
    assert c3.json()["email"] == "maria.lopez@acme.io"

    dup = await client.post(
        "/api/v1/contacts",
        headers=headers,
        json={"first_name": "Maria", "last_name": "Duplicada", "email": "MARIA.LOPEZ@acme.io"},
    )
    assert dup.status_code == 409
    assert dup.json()["error_code"] == "CONTACT_EMAIL_CONFLICT"

    # 3. Updating email to uppercase normalizes to lowercase and detects collisions
    upd = await client.patch(
        f"/api/v1/contacts/{c1.json()['id']}",
        headers=headers,
        json={"email": "Updated.One@Acme.IO"},
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["email"] == "updated.one@acme.io"

    upd_conflict = await client.patch(
        f"/api/v1/contacts/{c2.json()['id']}",
        headers=headers,
        json={"email": "UPDATED.ONE@acme.io"},
    )
    assert upd_conflict.status_code == 409
    assert upd_conflict.json()["error_code"] == "CONTACT_EMAIL_CONFLICT"

    # 4. Soft-deleted contact preserves clean email AND allows creating a new active contact with same email
    del_c3 = await client.delete(f"/api/v1/contacts/{c3.json()['id']}", headers=headers)
    assert del_c3.status_code == 204

    recreated = await client.post(
        "/api/v1/contacts",
        headers=headers,
        json={"first_name": "Maria", "last_name": "Nueva", "email": "maria.lopez@acme.io"},
    )
    assert recreated.status_code == 201, recreated.text

    # Restoring the soft-deleted c3 while recreated is active returns 409 CONTACT_EMAIL_CONFLICT
    restore_conflict = await client.post(f"/api/v1/contacts/{c3.json()['id']}/restore", headers=headers)
    assert restore_conflict.status_code == 409
    assert restore_conflict.json()["error_code"] == "CONTACT_EMAIL_CONFLICT"
