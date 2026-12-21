import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditEvent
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
