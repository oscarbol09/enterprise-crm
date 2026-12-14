"""
Contacts API Router: Tenant-Scoped CRUD, Custom Fields Validation, Multi-Company Affiliations,
Non-Destructive Contact Merge, Soft Delete, Roll-Up Timeline, Semantic Indexing & Outbox Events.
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.dependencies import get_tenant_db, get_verified_user, require_roles
from src.core.exceptions import AppHTTPException
from src.models.entities import (
    Account,
    CompanyAffiliation,
    Contact,
    Deal,
    DealParticipant,
    Interaction,
    OutboxEvent,
    PipelineStage,
    Task,
)
from src.schemas.crm import (
    AccountResponse,
    AuthenticatedUser,
    CompanyAffiliationResponse,
    ContactCreate,
    ContactMergeRequest,
    ContactResponse,
    ContactUpdate,
    CursorPaginatedTimelineResponse,
    DealResponse,
    InteractionResponse,
    LeadQualifyRequest,
    LeadQualifyResponse,
)
from src.services.audit_service import (
    apply_sql_keyset_cursor,
    fetch_interaction_timeline_page,
    record_entity_audit,
    slice_keyset_page,
)
from src.services.custom_fields_service import (
    apply_custom_field_sql_filter,
    matches_custom_field_filter,
    validate_entity_custom_fields,
)
from src.services.embedding_service import upsert_entity_embedding
from src.services.pipeline_service import (
    create_deal_with_initial_stage,
    ensure_default_pipeline,
)
from src.services.rbac_service import get_visible_owner_ids, verify_record_access

router = APIRouter(prefix="/contacts", tags=["Contacts"])

_WRITE_ROLES = ["admin", "sales_manager", "sales_rep"]


@router.get(
    "",
    response_model=list[ContactResponse],
    status_code=status.HTTP_200_OK,
    summary="List contacts belonging to the current tenant with RBAC and custom field filtering",
)
async def list_contacts(
    response: Response,
    q: str | None = Query(default=None, max_length=120),
    lifecycle_stage: str | None = Query(default=None),
    lead_status: str | None = Query(default=None),
    cf_key: str | None = Query(default=None, max_length=100),
    cf_value: str | None = Query(default=None, max_length=255),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: AuthenticatedUser = Depends(get_verified_user),
    db: AsyncSession = Depends(get_tenant_db),
):
    stmt = select(Contact).where(
        Contact.tenant_id == current_user.tenant_id,
        Contact.deleted_at.is_(None),
    )

    visible_owners = await get_visible_owner_ids(db, current_user)
    if visible_owners is not None:
        stmt = stmt.where(Contact.owner_id.in_(visible_owners))

    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Contact.first_name.ilike(pattern),
                Contact.last_name.ilike(pattern),
                Contact.email.ilike(pattern),
                Contact.job_title.ilike(pattern),
            )
        )
    if lifecycle_stage:
        stmt = stmt.where(Contact.lifecycle_stage == lifecycle_stage)
    if lead_status:
        stmt = stmt.where(Contact.lead_status == lead_status)

    stmt, cf_applied_in_sql = apply_custom_field_sql_filter(stmt, Contact, db, cf_key, cf_value)
    stmt = apply_sql_keyset_cursor(stmt, Contact, cursor, session=db)
    stmt = stmt.order_by(Contact.created_at.desc(), Contact.id.desc())
    if cf_applied_in_sql:
        stmt = stmt.limit(limit + 1)

    rows = list((await db.scalars(stmt)).all())
    if cf_key and not cf_applied_in_sql:
        rows = [c for c in rows if matches_custom_field_filter(c.metadata_, cf_key, cf_value)]

    page, next_cursor = slice_keyset_page(rows, limit)
    if next_cursor:
        response.headers["X-Next-Cursor"] = next_cursor
    return page


@router.post(
    "",
    response_model=ContactResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new contact with custom field validation, deduplication, semantic indexing, and outbox event",
)
async def create_contact(
    payload: ContactCreate,
    current_user: AuthenticatedUser = Depends(require_roles(_WRITE_ROLES)),
    db: AsyncSession = Depends(get_tenant_db),
):
    normalized_email = str(payload.email).strip().lower() if payload.email else None
    if normalized_email is not None:
        existing_contact = await db.scalar(
            select(Contact).where(
                Contact.tenant_id == current_user.tenant_id,
                func.lower(Contact.email) == normalized_email,
                Contact.deleted_at.is_(None),
            )
        )
        if existing_contact:
            raise AppHTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A contact with email '{normalized_email}' already exists in this tenant (ID: {existing_contact.id}).",
                error_code="CONTACT_EMAIL_CONFLICT",
            )

    if payload.account_id:
        acc_exists = await db.scalar(
            select(Account.id).where(
                Account.id == payload.account_id,
                Account.tenant_id == current_user.tenant_id,
                Account.deleted_at.is_(None),
            )
        )
        if not acc_exists:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Account {payload.account_id} not found in this tenant.",
            )

    validated_metadata = await validate_entity_custom_fields(
        db,
        current_user.tenant_id,
        "contact",
        payload.metadata,
    )

    new_contact = Contact(
        id=uuid.uuid4(),
        tenant_id=current_user.tenant_id,
        account_id=payload.account_id,
        owner_id=current_user.id,
        first_name=payload.first_name,
        last_name=payload.last_name,
        email=normalized_email,
        phone=payload.phone,
        job_title=payload.job_title,
        lifecycle_stage=payload.lifecycle_stage,
        lead_status=payload.lead_status,
        source_channel=payload.source_channel.lower() if payload.source_channel else None,
        metadata_=validated_metadata,
    )
    db.add(new_contact)

    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:
        raise AppHTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A contact with email '{normalized_email}' already exists in this tenant.",
            error_code="CONTACT_EMAIL_CONFLICT",
        ) from exc

    if payload.account_id:
        db.add(
            CompanyAffiliation(
                id=uuid.uuid4(),
                tenant_id=current_user.tenant_id,
                account_id=payload.account_id,
                contact_id=new_contact.id,
                role_title=payload.job_title,
                is_primary=True,
                is_active=True,
            )
        )

    profile_summary = (
        f"{new_contact.first_name} {new_contact.last_name} ({new_contact.email or 'no-email'}) "
        f"- {new_contact.job_title or 'N/A'} [{new_contact.lifecycle_stage}]"
    )
    await upsert_entity_embedding(
        session=db,
        tenant_id=current_user.tenant_id,
        entity_type="contact",
        entity_id=new_contact.id,
        text_content=profile_summary,
    )

    await record_entity_audit(
        db,
        tenant_id=current_user.tenant_id,
        entity_type="contact",
        entity_id=new_contact.id,
        action="CREATE",
        actor_user_id=current_user.id,
        changes={"email": new_contact.email, "account_id": str(payload.account_id) if payload.account_id else None},
    )

    outbox_event = OutboxEvent(
        id=uuid.uuid4(),
        tenant_id=current_user.tenant_id,
        aggregate_type="contact",
        aggregate_id=new_contact.id,
        event_type="ContactCreated",
        payload={
            "contact_id": str(new_contact.id),
            "email": new_contact.email,
            "full_name": f"{new_contact.first_name} {new_contact.last_name}",
            "created_by": str(current_user.id),
            "tenant_id": str(current_user.tenant_id),
        },
        status="pending",
    )
    db.add(outbox_event)
    await db.flush()
    await db.refresh(new_contact)
    return new_contact


@router.get(
    "/{contact_id}",
    response_model=ContactResponse,
    status_code=status.HTTP_200_OK,
    summary="Fetch a single contact by ID (transparently follows merged_into_id pointers)",
)
async def get_contact(
    contact_id: uuid.UUID,
    current_user: AuthenticatedUser = Depends(get_verified_user),
    db: AsyncSession = Depends(get_tenant_db),
):
    contact = await db.scalar(
        select(Contact).where(
            Contact.id == contact_id,
            Contact.tenant_id == current_user.tenant_id,
        )
    )
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Contact {contact_id} not found.")
    await verify_record_access(db, current_user, contact.owner_id, require_write=False)

    # Follow merged_into_id chain up to 5 hops so legacy bookmarks/webhooks never fail with 404
    hops = 0
    while contact and contact.merged_into_id is not None and hops < 5:
        contact = await db.scalar(
            select(Contact).where(
                Contact.id == contact.merged_into_id,
                Contact.tenant_id == current_user.tenant_id,
            )
        )
        hops += 1

    if not contact or contact.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Contact {contact_id} not found.")

    await verify_record_access(db, current_user, contact.owner_id, require_write=False)
    return contact


@router.patch(
    "/{contact_id}",
    response_model=ContactResponse,
    status_code=status.HTTP_200_OK,
    summary="Update an existing contact with custom field validation and RBAC ownership check",
)
async def update_contact(
    contact_id: uuid.UUID,
    payload: ContactUpdate,
    current_user: AuthenticatedUser = Depends(require_roles(_WRITE_ROLES)),
    db: AsyncSession = Depends(get_tenant_db),
):
    contact = await db.scalar(
        select(Contact)
        .where(
            Contact.id == contact_id,
            Contact.tenant_id == current_user.tenant_id,
            Contact.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Contact {contact_id} not found.")

    await verify_record_access(db, current_user, contact.owner_id, require_write=True)

    updates = payload.model_dump(exclude_unset=True)
    for non_null_field in ("first_name", "last_name", "lifecycle_stage", "lead_status", "lead_score"):
        if non_null_field in updates and updates[non_null_field] is None:
            raise AppHTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Field '{non_null_field}' cannot be null.",
                error_code="VALIDATION_ERROR",
            )

    if "account_id" in updates and updates["account_id"] is not None:
        acc_exists = await db.scalar(
            select(Account.id).where(
                Account.id == updates["account_id"],
                Account.tenant_id == current_user.tenant_id,
                Account.deleted_at.is_(None),
            )
        )
        if not acc_exists:
            raise AppHTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Account {updates['account_id']} not found in this tenant.",
                error_code="RESOURCE_NOT_FOUND",
            )

    changes_diff: dict[str, dict[str, str | None]] = {}

    if "metadata" in updates:
        raw_meta = updates.pop("metadata")
        contact.metadata_ = await validate_entity_custom_fields(
            db,
            current_user.tenant_id,
            "contact",
            raw_meta,
            is_partial=True,
            existing_metadata=contact.metadata_,
        )
        changes_diff["metadata"] = {"new": str(raw_meta)}

    for field, value in updates.items():
        if field == "source_channel" and isinstance(value, str):
            value = value.lower()
        elif field == "email":
            value = str(value).strip().lower() if value else None
        old_val = getattr(contact, field, None)
        setattr(contact, field, value)
        changes_diff[field] = {
            "old": str(old_val) if old_val is not None else None,
            "new": str(value) if value is not None else None,
        }

    target_email = contact.email
    if "email" in updates and target_email is not None:
        conflict = await db.scalar(
            select(Contact.id).where(
                Contact.tenant_id == current_user.tenant_id,
                Contact.id != contact.id,
                func.lower(Contact.email) == target_email,
                Contact.deleted_at.is_(None),
            )
        )
        if conflict:
            raise AppHTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A contact with email '{target_email}' already exists in this tenant.",
                error_code="CONTACT_EMAIL_CONFLICT",
            )

    await record_entity_audit(
        db,
        tenant_id=current_user.tenant_id,
        entity_type="contact",
        entity_id=contact.id,
        action="UPDATE",
        actor_user_id=current_user.id,
        changes=changes_diff,
    )

    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:
        err_text = str(exc.orig or exc).lower()
        if "uq_tenant_contact_email_active" in err_text or "contacts.email" in err_text or "email" in err_text:
            raise AppHTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A contact with email '{target_email}' already exists in this tenant.",
                error_code="CONTACT_EMAIL_CONFLICT",
            ) from exc
        raise AppHTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Integrity conflict while updating contact.",
            error_code="CONFLICT",
        ) from exc
    await db.refresh(contact)
    return contact


@router.delete(
    "/{contact_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Soft-delete a contact while preserving associated deal interactions and historical timeline",
)
async def delete_contact(
    contact_id: uuid.UUID,
    current_user: AuthenticatedUser = Depends(require_roles(["admin", "sales_manager"])),
    db: AsyncSession = Depends(get_tenant_db),
):
    contact = await db.scalar(
        select(Contact)
        .where(
            Contact.id == contact_id,
            Contact.tenant_id == current_user.tenant_id,
            Contact.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Contact {contact_id} not found.")

    now = datetime.now(UTC)
    original_email = contact.email
    contact.deleted_at = now

    await record_entity_audit(
        db,
        tenant_id=current_user.tenant_id,
        entity_type="contact",
        entity_id=contact.id,
        action="SOFT_DELETE",
        actor_user_id=current_user.id,
        changes={"deleted_email": original_email, "deleted_at": now.isoformat()},
    )
    await db.flush()
    return None


@router.post(
    "/{contact_id}/restore",
    response_model=ContactResponse,
    status_code=status.HTTP_200_OK,
    summary="Restore a soft-deleted contact (Undo Delete)",
)
async def restore_contact(
    contact_id: uuid.UUID,
    current_user: AuthenticatedUser = Depends(require_roles(["admin", "sales_manager"])),
    db: AsyncSession = Depends(get_tenant_db),
):
    contact = await db.scalar(
        select(Contact).where(
            Contact.id == contact_id,
            Contact.tenant_id == current_user.tenant_id,
            Contact.deleted_at.is_not(None),
            Contact.merged_into_id.is_(None),
        )
    )
    if not contact:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Soft-deleted contact {contact_id} not found.",
        )

    restored_email = contact.email.split("#deleted-")[0].strip().lower() if contact.email else None
    contact.email = restored_email
    contact.deleted_at = None

    await record_entity_audit(
        db,
        tenant_id=current_user.tenant_id,
        entity_type="contact",
        entity_id=contact.id,
        action="RESTORE",
        actor_user_id=current_user.id,
        changes={"restored_email": restored_email},
    )
    try:
        async with db.begin_nested():
            await db.flush()
    except IntegrityError as exc:
        raise AppHTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"An active contact with email '{restored_email}' already exists in this tenant.",
            error_code="CONTACT_EMAIL_CONFLICT",
        ) from exc
    await db.refresh(contact)
    return contact


@router.get(
    "/{contact_id}/affiliations",
    response_model=list[CompanyAffiliationResponse],
    status_code=status.HTTP_200_OK,
    summary="List all company affiliations for a contact",
)
async def list_contact_affiliations(
    contact_id: uuid.UUID,
    current_user: AuthenticatedUser = Depends(get_verified_user),
    db: AsyncSession = Depends(get_tenant_db),
):
    contact = await db.scalar(
        select(Contact)
        .where(
            Contact.id == contact_id,
            Contact.tenant_id == current_user.tenant_id,
            Contact.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Contact {contact_id} not found.")
    await verify_record_access(db, current_user, contact.owner_id, require_write=False)

    rows = await db.scalars(
        select(CompanyAffiliation)
        .where(
            CompanyAffiliation.tenant_id == current_user.tenant_id,
            CompanyAffiliation.contact_id == contact_id,
        )
        .order_by(CompanyAffiliation.is_primary.desc(), CompanyAffiliation.created_at.asc())
    )
    return list(rows.all())


@router.get(
    "/{contact_id}/timeline",
    response_model=CursorPaginatedTimelineResponse,
    status_code=status.HTTP_200_OK,
    summary="Fetch chronological activity timeline for a contact with keyset cursor pagination",
)
async def get_contact_timeline(
    contact_id: uuid.UUID,
    cursor: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    current_user: AuthenticatedUser = Depends(get_verified_user),
    db: AsyncSession = Depends(get_tenant_db),
):
    contact = await db.scalar(
        select(Contact)
        .where(
            Contact.id == contact_id,
            Contact.tenant_id == current_user.tenant_id,
            Contact.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if not contact:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Contact {contact_id} not found.")
    await verify_record_access(db, current_user, contact.owner_id, require_write=False)

    page_items, next_cursor = await fetch_interaction_timeline_page(
        db,
        tenant_id=current_user.tenant_id,
        where_clause=(Interaction.contact_id == contact_id),
        cursor=cursor,
        limit=limit,
    )
    return CursorPaginatedTimelineResponse(
        items=[InteractionResponse.model_validate(item) for item in page_items],
        next_cursor=next_cursor,
    )


@router.post(
    "/{target_contact_id}/merge",
    response_model=ContactResponse,
    status_code=status.HTTP_200_OK,
    summary="Non-destructively merge a duplicate contact into target contact, re-linking deals, interactions & tasks",
)
async def merge_contacts(
    target_contact_id: uuid.UUID,
    payload: ContactMergeRequest,
    current_user: AuthenticatedUser = Depends(require_roles(["admin", "sales_manager"])),
    db: AsyncSession = Depends(get_tenant_db),
):
    if target_contact_id == payload.source_contact_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot merge a contact into itself.",
        )

    target = await db.scalar(
        select(Contact).where(
            Contact.id == target_contact_id,
            Contact.tenant_id == current_user.tenant_id,
            Contact.deleted_at.is_(None),
        )
    )
    source = await db.scalar(
        select(Contact).where(
            Contact.id == payload.source_contact_id,
            Contact.tenant_id == current_user.tenant_id,
            Contact.deleted_at.is_(None),
        )
    )
    if not target or not source:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Target or source contact not found in this tenant.",
        )

    # 1. Re-link Deals, Interactions, and Tasks from source to target
    await db.execute(
        update(Deal)
        .where(Deal.tenant_id == current_user.tenant_id, Deal.contact_id == source.id)
        .values(contact_id=target.id)
    )
    await db.execute(
        update(Interaction)
        .where(Interaction.tenant_id == current_user.tenant_id, Interaction.contact_id == source.id)
        .values(contact_id=target.id)
    )
    await db.execute(
        update(Task)
        .where(Task.tenant_id == current_user.tenant_id, Task.contact_id == source.id)
        .values(contact_id=target.id)
    )

    # 2. Re-link non-conflicting CompanyAffiliations & DealParticipants
    target_aff_accounts = set(
        (
            await db.scalars(
                select(CompanyAffiliation.account_id).where(
                    CompanyAffiliation.tenant_id == current_user.tenant_id,
                    CompanyAffiliation.contact_id == target.id,
                )
            )
        ).all()
    )
    source_affs = list(
        (
            await db.scalars(
                select(CompanyAffiliation).where(
                    CompanyAffiliation.tenant_id == current_user.tenant_id,
                    CompanyAffiliation.contact_id == source.id,
                )
            )
        ).all()
    )
    for aff in source_affs:
        if aff.account_id not in target_aff_accounts:
            aff.contact_id = target.id
            aff.is_primary = False
        else:
            await db.delete(aff)

    target_part_deals = set(
        (
            await db.scalars(
                select(DealParticipant.deal_id).where(
                    DealParticipant.tenant_id == current_user.tenant_id,
                    DealParticipant.contact_id == target.id,
                )
            )
        ).all()
    )
    source_parts = list(
        (
            await db.scalars(
                select(DealParticipant).where(
                    DealParticipant.tenant_id == current_user.tenant_id,
                    DealParticipant.contact_id == source.id,
                )
            )
        ).all()
    )
    for part in source_parts:
        if part.deal_id not in target_part_deals:
            part.contact_id = target.id
        else:
            await db.delete(part)

    # 3. Enrich target profile fields & preserve secondary email in metadata
    if not target.phone and source.phone:
        target.phone = source.phone
    if not target.job_title and source.job_title:
        target.job_title = source.job_title
    if not target.account_id and source.account_id:
        target.account_id = source.account_id

    merged_meta = dict(source.metadata_ or {})
    merged_meta.update(target.metadata_ or {})
    secondary_emails = list(merged_meta.get("secondary_emails", []))
    source_original_email = source.email
    if source_original_email and source_original_email not in secondary_emails and source_original_email != target.email:
        secondary_emails.append(source_original_email)
    merged_meta["secondary_emails"] = secondary_emails
    target.metadata_ = merged_meta

    # 4. Soft-delete source contact and record merged_into_id redirect pointer
    now = datetime.now(UTC)
    source.merged_into_id = target.id
    source.deleted_at = now

    await record_entity_audit(
        db,
        tenant_id=current_user.tenant_id,
        entity_type="contact",
        entity_id=target.id,
        action="MERGE",
        actor_user_id=current_user.id,
        changes={
            "source_contact_id": str(source.id),
            "source_email": source_original_email,
            "target_contact_id": str(target.id),
        },
    )

    db.add(
        OutboxEvent(
            id=uuid.uuid4(),
            tenant_id=current_user.tenant_id,
            aggregate_type="contact",
            aggregate_id=target.id,
            event_type="ContactMerged",
            payload={
                "target_contact_id": str(target.id),
                "source_contact_id": str(source.id),
                "merged_email": source_original_email,
                "merged_by": str(current_user.id),
            },
            status="pending",
        )
    )

    await db.flush()
    await db.refresh(target)
    return target


async def _resolve_qualify_stage(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    stage_id: uuid.UUID | None,
) -> PipelineStage:
    if stage_id is not None:
        stage = await db.scalar(
            select(PipelineStage).where(
                PipelineStage.id == stage_id,
                PipelineStage.tenant_id == tenant_id,
            )
        )
        if not stage:
            raise AppHTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Stage {stage_id} does not exist in this tenant.",
                error_code="INVALID_PIPELINE_STAGE",
            )
        return stage

    stages = await ensure_default_pipeline(db, tenant_id)
    open_stages = [s for s in stages if not s.is_closed_won and not s.is_closed_lost]
    return open_stages[0] if open_stages else stages[0]


async def _resolve_qualify_account(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    owner_id: uuid.UUID,
    contact: Contact,
    payload: LeadQualifyRequest,
) -> Account | None:
    target_account_id = payload.account_id or contact.account_id
    if target_account_id is not None:
        account = await db.scalar(
            select(Account).where(
                Account.id == target_account_id,
                Account.tenant_id == tenant_id,
                Account.deleted_at.is_(None),
            )
        )
        if payload.account_id is not None and account is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Account {payload.account_id} not found in this tenant.",
            )
        if account is not None:
            return account

    if not payload.account_name:
        return None

    account = Account(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        owner_id=owner_id,
        name=payload.account_name,
        industry=payload.account_industry,
        metadata_={},
    )
    db.add(account)
    await db.flush()
    await record_entity_audit(
        db,
        tenant_id=tenant_id,
        entity_type="account",
        entity_id=account.id,
        action="CREATE",
        actor_user_id=owner_id,
        changes={"name": account.name, "industry": account.industry},
    )
    return account


@router.post(
    "/{contact_id}/qualify",
    response_model=LeadQualifyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Atomically qualify a lead into an opportunity Deal and optional Account",
)
async def qualify_lead(
    contact_id: uuid.UUID,
    payload: LeadQualifyRequest,
    current_user: AuthenticatedUser = Depends(require_roles(_WRITE_ROLES)),
    db: AsyncSession = Depends(get_tenant_db),
):
    contact = await db.scalar(
        select(Contact)
        .where(
            Contact.id == contact_id,
            Contact.tenant_id == current_user.tenant_id,
            Contact.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if not contact:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Contact {contact_id} not found.",
        )

    await verify_record_access(db, current_user, contact.owner_id, require_write=True)

    if contact.lead_status == "qualified":
        raise AppHTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Contact {contact_id} has already been qualified.",
            error_code="LEAD_ALREADY_QUALIFIED",
        )

    stage = await _resolve_qualify_stage(db, current_user.tenant_id, payload.stage_id)
    account = await _resolve_qualify_account(
        db,
        tenant_id=current_user.tenant_id,
        owner_id=current_user.id,
        contact=contact,
        payload=payload,
    )
    resolved_account_id = account.id if account is not None else None
    resolved_source_channel = (
        payload.source_channel.lower() if payload.source_channel else contact.source_channel
    )

    deal = await create_deal_with_initial_stage(
        db,
        tenant_id=current_user.tenant_id,
        owner_id=current_user.id,
        stage=stage,
        title=payload.deal_title,
        amount=payload.amount,
        currency=payload.currency,
        exchange_rate_to_usd=payload.exchange_rate_to_usd,
        account_id=resolved_account_id,
        contact_id=contact.id,
        expected_close_date=payload.expected_close_date,
        source_channel=resolved_source_channel,
        metadata=payload.deal_metadata,
    )

    if resolved_account_id is not None:
        contact.account_id = resolved_account_id
        await db.execute(
            update(CompanyAffiliation)
            .where(
                CompanyAffiliation.tenant_id == current_user.tenant_id,
                CompanyAffiliation.contact_id == contact.id,
                CompanyAffiliation.account_id != resolved_account_id,
                CompanyAffiliation.is_primary.is_(True),
            )
            .values(is_primary=False)
        )
        existing_aff = await db.scalar(
            select(CompanyAffiliation).where(
                CompanyAffiliation.tenant_id == current_user.tenant_id,
                CompanyAffiliation.account_id == resolved_account_id,
                CompanyAffiliation.contact_id == contact.id,
            )
        )
        if existing_aff is None:
            db.add(
                CompanyAffiliation(
                    id=uuid.uuid4(),
                    tenant_id=current_user.tenant_id,
                    account_id=resolved_account_id,
                    contact_id=contact.id,
                    role_title=contact.job_title,
                    is_primary=True,
                )
            )
        else:
            existing_aff.is_primary = True

    prev_status = contact.lead_status
    prev_stage = contact.lifecycle_stage
    contact.lead_status = "qualified"
    if contact.lifecycle_stage != "customer":
        contact.lifecycle_stage = "sales_qualified"

    await record_entity_audit(
        db,
        tenant_id=current_user.tenant_id,
        entity_type="contact",
        entity_id=contact.id,
        action="QUALIFY",
        actor_user_id=current_user.id,
        changes={
            "lead_status": {"old": prev_status, "new": contact.lead_status},
            "lifecycle_stage": {"old": prev_stage, "new": contact.lifecycle_stage},
            "deal_id": {"new": str(deal.id)},
        },
    )
    db.add(
        OutboxEvent(
            id=uuid.uuid4(),
            tenant_id=current_user.tenant_id,
            aggregate_type="contact",
            aggregate_id=contact.id,
            event_type="LeadQualified",
            payload={
                "contact_id": str(contact.id),
                "deal_id": str(deal.id),
                "account_id": str(resolved_account_id) if resolved_account_id else None,
                "qualified_by": str(current_user.id),
            },
            status="pending",
        )
    )

    await db.flush()
    await db.refresh(contact)
    await db.refresh(deal)
    if account is not None:
        await db.refresh(account)

    return LeadQualifyResponse(
        contact=ContactResponse.model_validate(contact),
        deal=DealResponse.model_validate(deal),
        account=AccountResponse.model_validate(account) if account is not None else None,
    )
