import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import String, and_, cast, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditEvent, Relation
from app.services.attributes import json_values_equal


def diff(old: dict[str, Any], new: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Поле-за-полем: {"field": {"old": ..., "new": ...}} только для изменившихся полей."""
    keys = old.keys() | new.keys()
    return {
        k: {"old": old.get(k), "new": new.get(k)}
        for k in sorted(keys)
        if k not in old or k not in new or not json_values_equal(old[k], new[k])
    }


def record(
    session: AsyncSession,
    *,
    entity: str,
    entity_id: object,
    action: str,
    actor: str,
    changes: dict | None = None,
    import_id: uuid.UUID | None = None,
    source: str = "api",
) -> None:
    """Добавляет событие в текущую транзакцию — коммитится вместе с изменением."""
    # FR-16: сохранение без фактических изменений не создаёт событие.
    if action == "update" and not changes:
        return
    session.add(
        AuditEvent(
            entity=entity,
            entity_id=str(entity_id),
            action=action,
            import_id=import_id,
            changes=changes or {},
            actor=actor,
            source=source,
        )
    )


async def list_events(
    session: AsyncSession,
    *,
    ci_id: uuid.UUID | None = None,
    entity: str | None = None,
    entity_id: str | None = None,
    actor: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[AuditEvent]:
    """FR-17: общая история или история CI с его связями, в том числе удалёнными."""
    if since is not None and since.tzinfo is None:
        since = since.replace(tzinfo=UTC)
    if until is not None and until.tzinfo is None:
        until = until.replace(tzinfo=UTC)
    if since is not None and until is not None and since >= until:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {"until": "Конец периода должен быть позже начала"},
        )

    stmt = select(AuditEvent)
    if ci_id is not None:
        attached = select(cast(Relation.id, String)).where(
            or_(Relation.source_id == ci_id, Relation.target_id == ci_id)
        )
        stmt = stmt.where(
            or_(
                and_(
                    AuditEvent.entity.in_(["ci", "is_editor"]), AuditEvent.entity_id == str(ci_id)
                ),
                and_(AuditEvent.entity == "relation", AuditEvent.entity_id.in_(attached)),
            )
        )
    if entity is not None:
        stmt = stmt.where(AuditEvent.entity == entity)
    if entity_id is not None:
        stmt = stmt.where(AuditEvent.entity_id == entity_id)
    if actor is not None:
        stmt = stmt.where(AuditEvent.actor == actor)
    if since is not None:
        stmt = stmt.where(AuditEvent.at >= since)
    if until is not None:
        stmt = stmt.where(AuditEvent.at < until)
    stmt = stmt.order_by(AuditEvent.at.desc(), AuditEvent.id.desc()).limit(limit).offset(offset)
    return list(await session.scalars(stmt))
