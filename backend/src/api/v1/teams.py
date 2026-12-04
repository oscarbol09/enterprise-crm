"""
Teams Management API Router: Create, List, Update & Delete Sales Teams under Tenant RLS.
"""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.dependencies import get_tenant_db, get_verified_user, require_roles
from src.core.exceptions import AppHTTPException
from src.models.entities import Team, User, UserInvitation
from src.schemas.crm import AuthenticatedUser, TeamCreate, TeamResponse, TeamUpdate

router = APIRouter(prefix="/teams", tags=["Teams"])

_MANAGE_ROLES = ["admin", "sales_manager"]


@router.get("", response_model=list[TeamResponse], status_code=status.HTTP_200_OK)
async def list_teams(
    current_user: AuthenticatedUser = Depends(get_verified_user),
    db: AsyncSession = Depends(get_tenant_db),
):
    rows = await db.scalars(
        select(Team).where(Team.tenant_id == current_user.tenant_id).order_by(Team.name.asc())
    )
    return list(rows.all())


@router.post("", response_model=TeamResponse, status_code=status.HTTP_201_CREATED)
async def create_team(
    payload: TeamCreate,
    current_user: AuthenticatedUser = Depends(require_roles(_MANAGE_ROLES)),
    db: AsyncSession = Depends(get_tenant_db),
):
    team = Team(
        id=uuid.uuid4(),
        tenant_id=current_user.tenant_id,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
    )
    db.add(team)
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:
        raise AppHTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Team '{team.name}' already exists in this workspace.",
            error_code="TEAM_NAME_CONFLICT",
        ) from exc
    await db.refresh(team)
    return team


@router.patch("/{team_id}", response_model=TeamResponse, status_code=status.HTTP_200_OK)
async def update_team(
    team_id: uuid.UUID,
    payload: TeamUpdate,
    current_user: AuthenticatedUser = Depends(require_roles(_MANAGE_ROLES)),
    db: AsyncSession = Depends(get_tenant_db),
):
    team = await db.scalar(
        select(Team).where(Team.id == team_id, Team.tenant_id == current_user.tenant_id)
    )
    if not team:
        raise AppHTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Team {team_id} not found.",
            error_code="RESOURCE_NOT_FOUND",
        )
    if payload.name is not None:
        team.name = payload.name.strip()
    if "description" in payload.model_fields_set:
        team.description = payload.description.strip() if payload.description else None

    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:
        raise AppHTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Team '{team.name}' already exists in this workspace.",
            error_code="TEAM_NAME_CONFLICT",
        ) from exc
    await db.refresh(team)
    return team


@router.delete("/{team_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_team(
    team_id: uuid.UUID,
    current_user: AuthenticatedUser = Depends(require_roles(_MANAGE_ROLES)),
    db: AsyncSession = Depends(get_tenant_db),
):
    team = await db.scalar(
        select(Team).where(Team.id == team_id, Team.tenant_id == current_user.tenant_id)
    )
    if not team:
        raise AppHTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Team {team_id} not found.",
            error_code="RESOURCE_NOT_FOUND",
        )
    await db.execute(
        update(User)
        .where(User.tenant_id == current_user.tenant_id, User.team_id == team_id)
        .values(team_id=None)
    )
    await db.execute(
        update(UserInvitation)
        .where(UserInvitation.tenant_id == current_user.tenant_id, UserInvitation.team_id == team_id)
        .values(team_id=None)
    )
    await db.delete(team)
    await db.flush()
    return None
