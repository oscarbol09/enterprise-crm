"""
System Audit Trail, Cursor Pagination & Hierarchical Activity Roll-Up Service.
"""

import base64
import json
import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.entities import Contact, Deal, EntityAuditLog, Interaction

logger = structlog.get_logger(__name__)


async def record_entity_audit(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    action: str,
    actor_user_id: uuid.UUID | None,
    changes: dict[str, Any],
) -> EntityAuditLog:
    """Writes an immutable system audit log entry separate from the sales activity timeline."""
    entry = EntityAuditLog(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor_user_id=actor_user_id,
        changes=changes,
    )
    session.add(entry)
    return entry


async def resolve_interaction_hierarchy(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    account_id: uuid.UUID | None,
    deal_id: uuid.UUID | None,
    contact_id: uuid.UUID | None,
    occurred_at: datetime | None = None,
    direction: str | None = None,
) -> tuple[uuid.UUID | None, uuid.UUID | None, uuid.UUID | None]:
    """
    Propagates `account_id` and `contact_id` up the entity graph at ingestion time
    so account-level timeline roll-ups execute in O(1) index seek time without multi-table UNIONs.
    Also updates `deal.last_interaction_at` and bidirectional inbound/outbound timestamps.
    """
    resolved_account_id = account_id
    resolved_contact_id = contact_id
    event_time = occurred_at or datetime.now(UTC)

    if deal_id:
        deal = await session.scalar(
            select(Deal).where(Deal.id == deal_id, Deal.tenant_id == tenant_id)
        )
        if deal:
            if resolved_account_id is None and deal.account_id is not None:
                resolved_account_id = deal.account_id
            if resolved_contact_id is None and deal.contact_id is not None:
                resolved_contact_id = deal.contact_id
            deal.last_interaction_at = event_time
            if direction == "inbound":
                deal.last_inbound_activity_at = event_time
            elif direction == "outbound":
                deal.last_outbound_activity_at = event_time

    if resolved_account_id is None and resolved_contact_id is not None:
        contact_acc = await session.scalar(
            select(Contact.account_id).where(
                Contact.id == resolved_contact_id,
                Contact.tenant_id == tenant_id,
            )
        )
        if contact_acc is not None:
            resolved_account_id = contact_acc

    return resolved_account_id, deal_id, resolved_contact_id


def encode_timeline_cursor(occurred_at: datetime, interaction_id: uuid.UUID) -> str:
    payload = {
        "ts": occurred_at.isoformat(),
        "id": str(interaction_id),
    }
    raw = json.dumps(payload).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode_timeline_cursor(cursor: str) -> tuple[datetime, uuid.UUID] | None:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        data = json.loads(raw)
        ts = datetime.fromisoformat(data["ts"])
        item_id = uuid.UUID(data["id"])
        return ts, item_id
    except Exception as exc:
        logger.warning("Ignoring invalid pagination cursor", error=str(exc))
        return None


def _normalize_cursor_timestamp(session: AsyncSession, ts: datetime) -> datetime:
    ts_utc = ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts.astimezone(UTC)
    bind = session.get_bind()
    if bind is not None and bind.dialect.name == "sqlite":
        return ts_utc.replace(tzinfo=None)
    return ts_utc


async def fetch_interaction_timeline_page(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    where_clause: Any,
    cursor: str | None,
    limit: int,
) -> tuple[list[Interaction], str | None]:
    """
    Executes keyset-paginated interaction queries strictly in SQL using
    `(occurred_at DESC, id DESC)` + `LIMIT (limit + 1)`.
    """
    stmt = select(Interaction).where(Interaction.tenant_id == tenant_id, where_clause)
    if cursor:
        decoded = decode_timeline_cursor(cursor)
        if decoded:
            cursor_ts, cursor_id = decoded
            bound_ts = _normalize_cursor_timestamp(session, cursor_ts)
            stmt = stmt.where(
                or_(
                    Interaction.occurred_at < bound_ts,
                    and_(Interaction.occurred_at == bound_ts, Interaction.id < cursor_id),
                )
            )
    stmt = stmt.order_by(Interaction.occurred_at.desc(), Interaction.id.desc()).limit(limit + 1)
    items = list((await session.scalars(stmt)).all())
    has_more = len(items) > limit
    page = items[:limit]
    next_cursor = encode_timeline_cursor(page[-1].occurred_at, page[-1].id) if has_more and page else None
    return page, next_cursor


def apply_sql_keyset_cursor(
    stmt: Any,
    model: Any,
    cursor: str | None,
    session: AsyncSession | None = None,
) -> Any:
    """
    Applies a composite keyset predicate `(created_at DESC, id DESC)` directly in SQL
    to avoid O(N) OFFSET scans on large CRM master tables.
    """
    if not cursor:
        return stmt
    decoded = decode_timeline_cursor(cursor)
    if not decoded:
        return stmt
    cursor_ts, cursor_id = decoded
    bound_ts = _normalize_cursor_timestamp(session, cursor_ts) if session is not None else cursor_ts
    return stmt.where(
        or_(
            model.created_at < bound_ts,
            and_(model.created_at == bound_ts, model.id < cursor_id),
        )
    )


def slice_keyset_page(items: list[Any], limit: int) -> tuple[list[Any], str | None]:
    """Slices a `limit + 1` result list into the current page and an optional next cursor."""
    has_more = len(items) > limit
    page = items[:limit]
    next_cursor: str | None = None
    if has_more and page:
        last = page[-1]
        next_cursor = encode_timeline_cursor(last.created_at, last.id)
    return page, next_cursor
