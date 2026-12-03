"""
Authentication & Session Service: Workspace Registration, Login, Refresh Token Rotation,
and Reuse Attack Detection under PostgreSQL Forced RLS.
"""

import uuid
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import set_tenant_rls_context
from src.core.security import (
    create_access_token,
    generate_refresh_token,
    get_password_hash_async,
    hash_token,
    verify_password_async,
)
from src.models.entities import PasswordResetToken, RefreshToken, Tenant, User, UserInvitation
from src.schemas.crm import (
    AcceptInviteRequest,
    AuthTokenResponse,
    LoginRequest,
    RegisterWorkspaceRequest,
    UserInfoResponse,
)
from src.services.pipeline_service import ensure_default_pipeline

logger = structlog.get_logger(__name__)


class AuthenticationError(Exception):
    """Raised when credentials or session tokens are invalid."""


class WorkspaceConflictError(Exception):
    """Raised when tenant slug or email conflicts with existing records."""


class AmbiguousTenantError(Exception):
    """Raised when an email exists in multiple tenants and tenant_slug was omitted."""


class TokenReuseDetectedError(AuthenticationError):
    """Raised when a revoked refresh token is replayed (possible session hijack)."""


class InvalidInvitationError(Exception):
    """Raised when an invitation token is invalid, revoked, used, or expired."""


class InvalidResetTokenError(Exception):
    """Raised when a password reset token is invalid, used, or expired."""


def _is_postgres(session: AsyncSession) -> bool:
    bind = session.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


async def lookup_tenant_by_slug(session: AsyncSession, slug: str) -> tuple[uuid.UUID, bool] | None:
    """Resolve a slug to (tenant_id, is_active) before any tenant is bound.

    Under Postgres the runtime role cannot read `tenants` without a bound tenant, so the
    lookup goes through a SECURITY DEFINER function that exposes only these two columns.
    """
    if _is_postgres(session):
        row = (
            await session.execute(
                text("SELECT tenant_id, is_active FROM lookup_tenant_by_slug(:slug)"), {"slug": slug}
            )
        ).first()
    else:
        row = (
            await session.execute(
                select(Tenant.id, Tenant.is_active).where(func.lower(Tenant.slug) == slug.strip().lower())
            )
        ).first()
    return (row[0], bool(row[1])) if row else None


def _utc_expiry(days: int) -> datetime:
    return datetime.now(UTC) + timedelta(days=days)


async def _issue_token_pair(
    session: AsyncSession,
    user: User,
    tenant: Tenant,
    family_id: uuid.UUID | None = None,
) -> AuthTokenResponse:
    access_token = create_access_token(
        user_id=str(user.id),
        tenant_id=str(tenant.id),
        role=user.role,
        email=user.email,
        full_name=user.full_name,
        team_id=str(user.team_id) if user.team_id else None,
    )

    raw_refresh = generate_refresh_token()
    refresh_record = RefreshToken(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        user_id=user.id,
        family_id=family_id or uuid.uuid4(),
        token_hash=hash_token(raw_refresh),
        is_revoked=False,
        expires_at=_utc_expiry(settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    session.add(refresh_record)
    await session.flush()

    return AuthTokenResponse(
        access_token=access_token,
        token_type="bearer",  # noqa: S106
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        refresh_token=raw_refresh,
        user=UserInfoResponse(
            id=user.id,
            tenant_id=tenant.id,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            team_id=user.team_id,
            locale="en" if user.locale == "en" else "es",
            tenant_name=tenant.name,
            tenant_slug=tenant.slug,
        ),
    )


async def register_workspace(session: AsyncSession, req: RegisterWorkspaceRequest) -> AuthTokenResponse:
    normalized_slug = req.tenant_slug.strip().lower()
    normalized_email = req.admin_email.strip().lower()

    if await lookup_tenant_by_slug(session, normalized_slug):
        raise WorkspaceConflictError(f"Workspace slug '{normalized_slug}' is already registered.")

    tenant = Tenant(
        id=uuid.uuid4(),
        name=req.tenant_name.strip(),
        slug=normalized_slug,
        plan_tier="enterprise",
        is_active=True,
    )
    # The tenants policy only accepts a row whose id matches the bound tenant, so bind first.
    await set_tenant_rls_context(session, tenant.id)
    session.add(tenant)
    await session.flush()

    password_hash = await get_password_hash_async(req.password)
    admin_user = User(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        email=normalized_email,
        password_hash=password_hash,
        full_name=req.admin_full_name.strip(),
        role="admin",
        is_active=True,
    )
    session.add(admin_user)
    await session.flush()

    await ensure_default_pipeline(session, tenant.id)
    return await _issue_token_pair(session, admin_user, tenant)


async def _resolve_tenant_for_login(
    session: AsyncSession,
    email: str,
    tenant_slug: str | None,
) -> Tenant:
    if tenant_slug:
        found = await lookup_tenant_by_slug(session, tenant_slug.strip().lower())
        if not found or not found[1]:
            raise AuthenticationError("Invalid credentials or inactive workspace.")
        await set_tenant_rls_context(session, found[0])
        tenant = await session.scalar(select(Tenant).where(Tenant.id == found[0]))
        if not tenant:
            raise AuthenticationError("Invalid credentials or inactive workspace.")
        return tenant

    if _is_postgres(session):
        rows = (
            await session.execute(
                text("SELECT tenant_id, tenant_slug, tenant_name FROM lookup_user_tenants_by_email(:email)"),
                {"email": email},
            )
        ).all()
        if not rows:
            raise AuthenticationError("Invalid email or password.")
        if len(rows) > 1:
            raise AmbiguousTenantError(
                "Multiple workspaces found for this email. Please specify your workspace slug."
            )
        tenant_id = rows[0][0]
        await set_tenant_rls_context(session, tenant_id)
        tenant = await session.scalar(select(Tenant).where(Tenant.id == tenant_id, Tenant.is_active == True))  # noqa: E712
        if not tenant:
            raise AuthenticationError("Workspace is inactive.")
        return tenant

    # SQLite fallback for hermetic unit tests
    stmt = (
        select(Tenant)
        .join(User, User.tenant_id == Tenant.id)
        .where(User.email == email, User.is_active == True, Tenant.is_active == True)  # noqa: E712
    )
    tenants = list((await session.scalars(stmt)).all())
    if not tenants:
        raise AuthenticationError("Invalid email or password.")
    if len(tenants) > 1:
        raise AmbiguousTenantError(
            "Multiple workspaces found for this email. Please specify your workspace slug."
        )
    return tenants[0]


async def authenticate_user(session: AsyncSession, req: LoginRequest) -> AuthTokenResponse:
    normalized_email = req.email.strip().lower()
    tenant = await _resolve_tenant_for_login(session, normalized_email, req.tenant_slug)

    await set_tenant_rls_context(session, tenant.id)

    user = await session.scalar(
        select(User).where(
            User.tenant_id == tenant.id,
            User.email == normalized_email,
            User.is_active == True,  # noqa: E712
        )
    )
    if not user:
        raise AuthenticationError("Invalid email or password.")

    valid = await verify_password_async(req.password, user.password_hash)
    if not valid:
        raise AuthenticationError("Invalid email or password.")

    return await _issue_token_pair(session, user, tenant)


async def _find_refresh_token_record(
    session: AsyncSession, token_hash: str
) -> tuple[RefreshToken | None, uuid.UUID | None]:
    if _is_postgres(session):
        tenant_id = await session.scalar(
            text("SELECT lookup_refresh_token_tenant(:token_hash)"),
            {"token_hash": token_hash},
        )
        if not tenant_id:
            return None, None
        await set_tenant_rls_context(session, tenant_id)

    record = await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if not record:
        return None, None
    return record, record.tenant_id


async def rotate_refresh_token(session: AsyncSession, raw_refresh_token: str) -> AuthTokenResponse:
    token_hash = hash_token(raw_refresh_token)
    record, tenant_id = await _find_refresh_token_record(session, token_hash)

    if not record or not tenant_id:
        raise AuthenticationError("Invalid refresh token.")

    if record.is_revoked:
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == record.family_id, RefreshToken.tenant_id == tenant_id)
            .values(is_revoked=True)
        )
        await session.commit()
        logger.warning(
            "Refresh token reuse detected; revoked entire token family",
            user_id=str(record.user_id),
            tenant_id=str(tenant_id),
            family_id=str(record.family_id),
        )
        raise TokenReuseDetectedError("Token reuse detected. All sessions in this family have been revoked.")

    now = datetime.now(UTC)
    expires_at = record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= now:
        record.is_revoked = True
        await session.flush()
        raise AuthenticationError("Refresh token has expired.")

    user = await session.scalar(select(User).where(User.id == record.user_id, User.is_active == True))  # noqa: E712
    tenant = await session.scalar(select(Tenant).where(Tenant.id == tenant_id, Tenant.is_active == True))  # noqa: E712
    if not user or not tenant:
        raise AuthenticationError("User or workspace is inactive.")

    record.is_revoked = True
    await session.flush()
    return await _issue_token_pair(session, user, tenant, family_id=record.family_id)


async def revoke_refresh_family(session: AsyncSession, raw_refresh_token: str) -> None:
    token_hash = hash_token(raw_refresh_token)
    record, tenant_id = await _find_refresh_token_record(session, token_hash)
    if record and tenant_id:
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == record.family_id, RefreshToken.tenant_id == tenant_id)
            .values(is_revoked=True)
        )
        await session.flush()


async def revoke_all_user_sessions(
    session: AsyncSession, *, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.tenant_id == tenant_id, RefreshToken.user_id == user_id)
        .values(is_revoked=True)
    )


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


async def accept_invitation(session: AsyncSession, req: AcceptInviteRequest) -> AuthTokenResponse:
    token_hash = hash_token(req.token)
    if _is_postgres(session):
        row = (
            await session.execute(
                text("SELECT tenant_id, invitation_id FROM lookup_invitation_by_hash(:token_hash)"),
                {"token_hash": token_hash},
            )
        ).first()
        if not row:
            raise InvalidInvitationError("Invitation token is invalid or expired.")
        await set_tenant_rls_context(session, row[0])
        invitation = await session.scalar(select(UserInvitation).where(UserInvitation.id == row[1]))
    else:
        invitation = await session.scalar(
            select(UserInvitation).where(UserInvitation.token_hash == token_hash)
        )

    now = datetime.now(UTC)
    if (
        not invitation
        or invitation.accepted_at is not None
        or invitation.revoked_at is not None
        or _ensure_utc(invitation.expires_at) <= now
    ):
        raise InvalidInvitationError("Invitation token is invalid or expired.")

    tenant = await session.scalar(
        select(Tenant).where(Tenant.id == invitation.tenant_id, Tenant.is_active == True)  # noqa: E712
    )
    if not tenant:
        raise InvalidInvitationError("Target workspace is inactive.")

    existing_user = await session.scalar(
        select(User).where(
            User.tenant_id == invitation.tenant_id,
            func.lower(User.email) == invitation.email.strip().lower(),
        )
    )
    if existing_user:
        raise WorkspaceConflictError("A user with this email already exists in the workspace.")

    password_hash = await get_password_hash_async(req.password)
    new_user = User(
        id=uuid.uuid4(),
        tenant_id=invitation.tenant_id,
        email=invitation.email.strip().lower(),
        password_hash=password_hash,
        full_name=(req.full_name or invitation.full_name).strip(),
        role=invitation.role,
        team_id=invitation.team_id,
        locale=req.locale,
        is_active=True,
    )
    session.add(new_user)
    invitation.accepted_at = now
    await session.flush()
    return await _issue_token_pair(session, new_user, tenant)


async def request_password_reset(
    session: AsyncSession,
    *,
    email: str,
    tenant_slug: str | None = None,
) -> tuple[User, str] | None:
    normalized_email = email.strip().lower()
    try:
        tenant = await _resolve_tenant_for_login(session, normalized_email, tenant_slug)
    except (AuthenticationError, AmbiguousTenantError):
        return None

    await set_tenant_rls_context(session, tenant.id)
    user = await session.scalar(
        select(User).where(
            User.tenant_id == tenant.id,
            User.email == normalized_email,
            User.is_active == True,  # noqa: E712
        )
    )
    if not user:
        return None

    raw_token = generate_refresh_token()
    reset_record = PasswordResetToken(
        id=uuid.uuid4(),
        tenant_id=tenant.id,
        user_id=user.id,
        token_hash=hash_token(raw_token),
        expires_at=datetime.now(UTC) + timedelta(minutes=settings.PASSWORD_RESET_EXPIRE_MINUTES),
    )
    session.add(reset_record)
    await session.flush()
    return user, raw_token


async def reset_password(session: AsyncSession, *, token: str, new_password: str) -> None:
    token_hash = hash_token(token)
    if _is_postgres(session):
        row = (
            await session.execute(
                text("SELECT tenant_id, reset_id FROM lookup_password_reset_by_hash(:token_hash)"),
                {"token_hash": token_hash},
            )
        ).first()
        if not row:
            raise InvalidResetTokenError("Password reset token is invalid or expired.")
        await set_tenant_rls_context(session, row[0])
        reset_record = await session.scalar(
            select(PasswordResetToken).where(PasswordResetToken.id == row[1])
        )
    else:
        reset_record = await session.scalar(
            select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
        )

    now = datetime.now(UTC)
    if (
        not reset_record
        or reset_record.used_at is not None
        or _ensure_utc(reset_record.expires_at) <= now
    ):
        raise InvalidResetTokenError("Password reset token is invalid or expired.")

    user = await session.scalar(
        select(User).where(
            User.id == reset_record.user_id,
            User.tenant_id == reset_record.tenant_id,
            User.is_active == True,  # noqa: E712
        )
    )
    if not user:
        raise InvalidResetTokenError("User account is inactive or no longer exists.")

    user.password_hash = await get_password_hash_async(new_password)
    reset_record.used_at = now
    await revoke_all_user_sessions(session, tenant_id=reset_record.tenant_id, user_id=user.id)
    await session.flush()
