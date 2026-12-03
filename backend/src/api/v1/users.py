"""
Workspace User Management & Email Invitations Router.
Enforces privilege-escalation boundaries, immediate session revocation on deactivation,
and protection against demoting or deactivating the last active admin.
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.dependencies import get_tenant_db, get_verified_user, require_roles
from src.core.exceptions import AppHTTPException
from src.core.security import generate_refresh_token, hash_token
from src.models.entities import Team, Tenant, User, UserInvitation
from src.schemas.crm import (
    AuthenticatedUser,
    UserDirectoryResponse,
    UserInvitationResponse,
    UserInviteRequest,
    UserUpdateRequest,
)
from src.services.audit_service import record_entity_audit
from src.services.auth_service import revoke_all_user_sessions
from src.services.mailer_service import build_invitation_email, get_email_sender

router = APIRouter(prefix="/users", tags=["Users & Invitations"])

_MANAGE_ROLES = ["admin", "sales_manager"]


@router.get("", response_model=list[UserDirectoryResponse], status_code=status.HTTP_200_OK)
async def list_workspace_users(
    current_user: AuthenticatedUser = Depends(get_verified_user),
    db: AsyncSession = Depends(get_tenant_db),
):
    rows = await db.scalars(
        select(User)
        .where(User.tenant_id == current_user.tenant_id)
        .order_by(User.full_name.asc(), User.email.asc())
    )
    return list(rows.all())


@router.get("/invitations", response_model=list[UserInvitationResponse], status_code=status.HTTP_200_OK)
async def list_invitations(
    current_user: AuthenticatedUser = Depends(require_roles(_MANAGE_ROLES)),
    db: AsyncSession = Depends(get_tenant_db),
):
    rows = await db.scalars(
        select(UserInvitation)
        .where(UserInvitation.tenant_id == current_user.tenant_id)
        .order_by(UserInvitation.created_at.desc())
    )
    return list(rows.all())


@router.post("/invite", response_model=UserInvitationResponse, status_code=status.HTTP_201_CREATED)
async def invite_user(
    payload: UserInviteRequest,
    current_user: AuthenticatedUser = Depends(require_roles(_MANAGE_ROLES)),
    db: AsyncSession = Depends(get_tenant_db),
):
    if payload.role == "admin" and current_user.role != "admin":
        raise AppHTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only workspace admins can invite another admin.",
            error_code="RBAC_FORBIDDEN",
        )

    normalized_email = str(payload.email).strip().lower()
    existing_user = await db.scalar(
        select(User.id).where(
            User.tenant_id == current_user.tenant_id,
            func.lower(User.email) == normalized_email,
        )
    )
    if existing_user:
        raise AppHTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A user with email '{normalized_email}' already exists in this workspace.",
            error_code="USER_EMAIL_CONFLICT",
        )

    if payload.team_id is not None:
        team_exists = await db.scalar(
            select(Team.id).where(Team.id == payload.team_id, Team.tenant_id == current_user.tenant_id)
        )
        if not team_exists:
            raise AppHTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Team {payload.team_id} not found.",
                error_code="RESOURCE_NOT_FOUND",
            )

    now = datetime.now(UTC)
    await db.execute(
        update(UserInvitation)
        .where(
            UserInvitation.tenant_id == current_user.tenant_id,
            func.lower(UserInvitation.email) == normalized_email,
            UserInvitation.accepted_at.is_(None),
            UserInvitation.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )

    raw_token = generate_refresh_token()
    invitation = UserInvitation(
        id=uuid.uuid4(),
        tenant_id=current_user.tenant_id,
        email=normalized_email,
        full_name=payload.full_name.strip(),
        role=payload.role,
        team_id=payload.team_id,
        token_hash=hash_token(raw_token),
        invited_by=current_user.id,
        expires_at=now + timedelta(hours=settings.INVITATION_EXPIRE_HOURS),
    )
    db.add(invitation)

    tenant = await db.scalar(select(Tenant).where(Tenant.id == current_user.tenant_id))
    workspace_name = tenant.name if tenant else "Enterprise CRM"

    await record_entity_audit(
        db,
        tenant_id=current_user.tenant_id,
        entity_type="user_invitation",
        entity_id=invitation.id,
        action="CREATE",
        actor_user_id=current_user.id,
        changes={"email": normalized_email, "role": payload.role},
    )
    await db.flush()
    await db.refresh(invitation)

    email_payload = build_invitation_email(
        to_email=normalized_email,
        full_name=invitation.full_name,
        workspace_name=workspace_name,
        raw_token=raw_token,
    )
    await get_email_sender().send(email_payload)
    return invitation


@router.delete("/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invitation(
    invitation_id: uuid.UUID,
    current_user: AuthenticatedUser = Depends(require_roles(_MANAGE_ROLES)),
    db: AsyncSession = Depends(get_tenant_db),
):
    invitation = await db.scalar(
        select(UserInvitation).where(
            UserInvitation.id == invitation_id,
            UserInvitation.tenant_id == current_user.tenant_id,
            UserInvitation.accepted_at.is_(None),
            UserInvitation.revoked_at.is_(None),
        )
    )
    if not invitation:
        raise AppHTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Pending invitation {invitation_id} not found.",
            error_code="RESOURCE_NOT_FOUND",
        )
    invitation.revoked_at = datetime.now(UTC)
    await db.flush()
    return None


@router.patch("/{user_id}", response_model=UserDirectoryResponse, status_code=status.HTTP_200_OK)
async def update_workspace_user(
    user_id: uuid.UUID,
    payload: UserUpdateRequest,
    current_user: AuthenticatedUser = Depends(require_roles(_MANAGE_ROLES)),
    db: AsyncSession = Depends(get_tenant_db),
):
    target_user = await db.scalar(
        select(User).where(User.id == user_id, User.tenant_id == current_user.tenant_id)
    )
    if not target_user:
        raise AppHTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User {user_id} not found.",
            error_code="RESOURCE_NOT_FOUND",
        )

    updates = payload.model_dump(exclude_unset=True)
    for non_null_field in ("role", "is_active"):
        if non_null_field in updates and updates[non_null_field] is None:
            raise AppHTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Field '{non_null_field}' cannot be null.",
                error_code="VALIDATION_ERROR",
            )
    if current_user.role != "admin":
        if "role" in updates or "is_active" in updates or target_user.role == "admin":
            raise AppHTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only workspace admins can change roles, active status, or admin memberships.",
                error_code="RBAC_FORBIDDEN",
            )

    next_role = updates.get("role", target_user.role)
    next_active = updates.get("is_active", target_user.is_active)

    demoting_or_deactivating_admin = (
        target_user.role == "admin"
        and target_user.is_active
        and (next_role != "admin" or not next_active)
    )
    if demoting_or_deactivating_admin:
        other_active_admins = await db.scalar(
            select(func.count(User.id)).where(
                User.tenant_id == current_user.tenant_id,
                User.role == "admin",
                User.is_active.is_(True),
                User.id != target_user.id,
            )
        )
        if not other_active_admins:
            raise AppHTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot demote or deactivate the last active admin in this workspace.",
                error_code="LAST_ADMIN_PROTECTED",
            )

    if "team_id" in updates and updates["team_id"] is not None:
        team_exists = await db.scalar(
            select(Team.id).where(
                Team.id == updates["team_id"],
                Team.tenant_id == current_user.tenant_id,
            )
        )
        if not team_exists:
            raise AppHTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Team {updates['team_id']} not found.",
                error_code="RESOURCE_NOT_FOUND",
            )

    changes: dict[str, dict[str, str | bool | None]] = {}
    for field in ("role", "team_id", "is_active"):
        if field in updates:
            old_val = getattr(target_user, field)
            new_val = updates[field]
            setattr(target_user, field, new_val)
            changes[field] = {
                "old": str(old_val) if isinstance(old_val, uuid.UUID) else old_val,
                "new": str(new_val) if isinstance(new_val, uuid.UUID) else new_val,
            }

    if target_user.is_active is False:
        await revoke_all_user_sessions(
            db,
            tenant_id=current_user.tenant_id,
            user_id=target_user.id,
        )

    await record_entity_audit(
        db,
        tenant_id=current_user.tenant_id,
        entity_type="user",
        entity_id=target_user.id,
        action="UPDATE",
        actor_user_id=current_user.id,
        changes=changes,
    )
    await db.flush()
    await db.refresh(target_user)
    return target_user
