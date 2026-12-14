"""
Authentication API Router: Workspace Registration, Login, Refresh Rotation, Logout & Workspace Governance Settings.
"""

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.database import get_raw_db
from src.core.dependencies import get_tenant_db, get_verified_user, require_roles
from src.core.exceptions import AppHTTPException
from src.core.rate_limit import enforce_rate_limit, rate_limit
from src.models.entities import Tenant, User
from src.schemas.crm import (
    AcceptInviteRequest,
    AuthenticatedUser,
    AuthTokenResponse,
    ForgotPasswordRequest,
    LoginRequest,
    RefreshRequest,
    RegisterWorkspaceRequest,
    ResetPasswordRequest,
    UserInfoResponse,
    UserPreferencesUpdate,
    WorkspaceSettingsResponse,
    WorkspaceSettingsUpdate,
)
from src.services.auth_service import (
    AmbiguousTenantError,
    AuthenticationError,
    InvalidInvitationError,
    InvalidResetTokenError,
    TokenReuseDetectedError,
    WorkspaceConflictError,
    accept_invitation,
    authenticate_user,
    register_workspace,
    request_password_reset,
    reset_password,
    revoke_refresh_family,
    rotate_refresh_token,
)
from src.services.mailer_service import build_password_reset_email, get_email_sender

router = APIRouter(prefix="/auth", tags=["Authentication & Identity"])

REFRESH_COOKIE_NAME = "crm_refresh_token"
REFRESH_COOKIE_PATH = f"{settings.API_V1_STR}/auth"


LOGIN_ATTEMPTS_PER_ACCOUNT = 10
LOGIN_ACCOUNT_WINDOW_SECONDS = 15 * 60


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path=REFRESH_COOKIE_PATH,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
    )


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("auth_register", limit=10, window_seconds=60))],
    summary="Provision a new multi-tenant workspace, default pipeline, and admin account",
)
async def register(
    payload: RegisterWorkspaceRequest,
    response: Response,
    db: AsyncSession = Depends(get_raw_db),
):
    try:
        tokens = await register_workspace(db, payload)
    except WorkspaceConflictError as exc:
        raise AppHTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
            error_code="AUTH_WORKSPACE_CONFLICT",
        ) from exc

    _set_refresh_cookie(response, tokens.refresh_token)
    return tokens


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(rate_limit("auth_login", limit=20, window_seconds=60))],
    summary="Authenticate user and issue JWT access token + HttpOnly rotated refresh cookie",
)
async def login(
    payload: LoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_raw_db),
):
    # Per-account budget on top of the per-IP one: slows password spraying spread across many IPs.
    await enforce_rate_limit(
        "auth_login_account",
        f"{(payload.tenant_slug or '*')}:{payload.email.strip().lower()}",
        limit=LOGIN_ATTEMPTS_PER_ACCOUNT,
        window_seconds=LOGIN_ACCOUNT_WINDOW_SECONDS,
    )
    try:
        tokens = await authenticate_user(db, payload)
    except AmbiguousTenantError as exc:
        raise AppHTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
            error_code="AUTH_AMBIGUOUS_TENANT",
        ) from exc
    except AuthenticationError as exc:
        raise AppHTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            error_code="AUTH_INVALID_CREDENTIALS",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    _set_refresh_cookie(response, tokens.refresh_token)
    return tokens


@router.post(
    "/refresh",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(rate_limit("auth_refresh", limit=30, window_seconds=60))],
    summary="Rotate refresh token family and issue a new access token",
)
async def refresh_session(
    response: Response,
    payload: RefreshRequest | None = None,
    crm_refresh_token: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_raw_db),
):
    raw_token = (payload.refresh_token if payload and payload.refresh_token else None) or crm_refresh_token
    if not raw_token:
        raise AppHTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing refresh token cookie or payload.",
            error_code="AUTH_MISSING_REFRESH_TOKEN",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        tokens = await rotate_refresh_token(db, raw_token)
    except TokenReuseDetectedError as exc:
        response.delete_cookie(key=REFRESH_COOKIE_NAME, path=REFRESH_COOKIE_PATH)
        raise AppHTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            error_code="AUTH_TOKEN_REUSE_DETECTED",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except AuthenticationError as exc:
        response.delete_cookie(key=REFRESH_COOKIE_NAME, path=REFRESH_COOKIE_PATH)
        raise AppHTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            error_code="AUTH_INVALID_REFRESH_TOKEN",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    _set_refresh_cookie(response, tokens.refresh_token)
    return tokens


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke active refresh token family and clear session cookie",
)
async def logout(
    response: Response,
    payload: RefreshRequest | None = None,
    crm_refresh_token: str | None = Cookie(default=None),
    db: AsyncSession = Depends(get_raw_db),
):
    raw_token = (payload.refresh_token if payload and payload.refresh_token else None) or crm_refresh_token
    if raw_token:
        await revoke_refresh_family(db, raw_token)
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path=REFRESH_COOKIE_PATH)
    return None


@router.get(
    "/me",
    response_model=UserInfoResponse,
    status_code=status.HTTP_200_OK,
    summary="Return currently authenticated user and tenant context",
)
async def get_me(
    current_user: AuthenticatedUser = Depends(get_verified_user),
    db: AsyncSession = Depends(get_tenant_db),
):
    tenant = await db.scalar(select(Tenant).where(Tenant.id == current_user.tenant_id))
    return UserInfoResponse(
        id=current_user.id,
        tenant_id=current_user.tenant_id,
        email=current_user.email,
        full_name=current_user.full_name,
        role=current_user.role,
        team_id=current_user.team_id,
        locale=current_user.locale,
        tenant_name=tenant.name if tenant else None,
        tenant_slug=tenant.slug if tenant else None,
    )


@router.patch(
    "/me/preferences",
    response_model=UserInfoResponse,
    status_code=status.HTTP_200_OK,
    summary="Update authenticated user's UI language preference",
)
async def update_my_preferences(
    payload: UserPreferencesUpdate,
    current_user: AuthenticatedUser = Depends(get_verified_user),
    db: AsyncSession = Depends(get_tenant_db),
):
    user = await db.scalar(
        select(User).where(User.id == current_user.id, User.tenant_id == current_user.tenant_id)
    )
    if not user:
        raise AppHTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Authenticated user not found.",
            error_code="RESOURCE_NOT_FOUND",
        )
    user.locale = payload.locale
    await db.flush()
    tenant = await db.scalar(select(Tenant).where(Tenant.id == current_user.tenant_id))
    return UserInfoResponse(
        id=user.id,
        tenant_id=user.tenant_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        team_id=user.team_id,
        locale="en" if user.locale == "en" else "es",
        tenant_name=tenant.name if tenant else None,
        tenant_slug=tenant.slug if tenant else None,
    )


@router.post(
    "/accept-invite",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("auth_accept_invite", limit=20, window_seconds=60))],
    summary="Accept a workspace invitation, set password, and establish session",
)
async def accept_invite_route(
    payload: AcceptInviteRequest,
    response: Response,
    db: AsyncSession = Depends(get_raw_db),
):
    try:
        tokens = await accept_invitation(db, payload)
    except InvalidInvitationError as exc:
        raise AppHTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
            error_code="AUTH_INVALID_INVITATION",
        ) from exc
    except WorkspaceConflictError as exc:
        raise AppHTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
            error_code="USER_EMAIL_CONFLICT",
        ) from exc

    _set_refresh_cookie(response, tokens.refresh_token)
    return tokens


@router.post(
    "/forgot-password",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(rate_limit("auth_forgot_password", limit=10, window_seconds=60))],
    summary="Request a password reset email (uniform response prevents account enumeration)",
)
async def forgot_password_route(
    payload: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_raw_db),
):
    issued = await request_password_reset(db, email=str(payload.email), tenant_slug=payload.tenant_slug)
    if issued is not None:
        user, raw_token = issued
        email_payload = build_password_reset_email(
            to_email=user.email,
            full_name=user.full_name,
            raw_token=raw_token,
        )
        await get_email_sender().send(email_payload)
    return {"accepted": True}


@router.post(
    "/reset-password",
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(rate_limit("auth_reset_password", limit=10, window_seconds=60))],
    summary="Reset password with a single-use token and revoke all existing sessions",
)
async def reset_password_route(
    payload: ResetPasswordRequest,
    response: Response,
    db: AsyncSession = Depends(get_raw_db),
):
    try:
        await reset_password(db, token=payload.token, new_password=payload.new_password)
    except InvalidResetTokenError as exc:
        raise AppHTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
            error_code="AUTH_INVALID_RESET_TOKEN",
        ) from exc
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path=REFRESH_COOKIE_PATH)
    return {"reset": True}


@router.get(
    "/workspace-settings",
    response_model=WorkspaceSettingsResponse,
    status_code=status.HTTP_200_OK,
    summary="Fetch tenant RBAC visibility mode and email sync privacy domains",
)
async def get_workspace_settings(
    current_user: AuthenticatedUser = Depends(get_verified_user),
    db: AsyncSession = Depends(get_tenant_db),
):
    tenant = await db.scalar(select(Tenant).where(Tenant.id == current_user.tenant_id))
    cfg = dict(tenant.settings or {}) if tenant else {}
    return WorkspaceSettingsResponse(
        tenant_id=current_user.tenant_id,
        record_visibility_mode=str(cfg.get("record_visibility_mode", "all")),
        enforce_owner_write_guard=bool(cfg.get("enforce_owner_write_guard", False)),
        internal_domains=list(cfg.get("internal_domains", [])),
    )


@router.patch(
    "/workspace-settings",
    response_model=WorkspaceSettingsResponse,
    status_code=status.HTTP_200_OK,
    summary="Update workspace RBAC visibility scope and internal email sync privacy settings",
)
async def update_workspace_settings(
    payload: WorkspaceSettingsUpdate,
    current_user: AuthenticatedUser = Depends(require_roles(["admin"])),
    db: AsyncSession = Depends(get_tenant_db),
):
    tenant = await db.scalar(select(Tenant).where(Tenant.id == current_user.tenant_id))
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found.")

    cfg = dict(tenant.settings or {})
    if payload.record_visibility_mode is not None:
        cfg["record_visibility_mode"] = payload.record_visibility_mode
    if payload.enforce_owner_write_guard is not None:
        cfg["enforce_owner_write_guard"] = payload.enforce_owner_write_guard
    if payload.internal_domains is not None:
        cfg["internal_domains"] = [d.strip().lower() for d in payload.internal_domains if d.strip()]

    tenant.settings = cfg
    await db.flush()
    await db.refresh(tenant)

    return WorkspaceSettingsResponse(
        tenant_id=tenant.id,
        record_visibility_mode=str(cfg.get("record_visibility_mode", "all")),
        enforce_owner_write_guard=bool(cfg.get("enforce_owner_write_guard", False)),
        internal_domains=list(cfg.get("internal_domains", [])),
    )
