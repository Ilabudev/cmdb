"""FR-6: предпросмотр изменений схемы и применение подтверждённых удалений."""

import hashlib
import json
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CI, CIType, Relation
from app.schemas import (
    TypeChangeConflict,
    TypeChangeRemoval,
    TypeChangeRemovedValue,
    TypeChangeReport,
)
from app.services import audit
from app.services.attributes import (
    AttributeValidationError,
    prune_removed_attributes,
    validate_ci_attributes,
)


@dataclass
class AttributeRemoval:
    record: CI | Relation
    attributes: dict
    fields: list[str]


def removed_values(
    original: object, pruned: object, path: str = ""
) -> list[TypeChangeRemovedValue]:
    """Извлекает исходные удаляемые значения, включая вложенные поля и ключи с точками."""
    result = []
    if isinstance(original, dict) and isinstance(pruned, dict):
        for key, value in original.items():
            field_path = f"{path}.{key}" if path else key
            if key not in pruned:
                result.append(TypeChangeRemovedValue(field=field_path, value=value))
            else:
                result.extend(removed_values(value, pruned[key], field_path))
    elif isinstance(original, list) and isinstance(pruned, list):
        for index, (value, remaining) in enumerate(zip(original, pruned, strict=True)):
            field_path = f"{path}.{index}" if path else str(index)
            result.extend(removed_values(value, remaining, field_path))
    return sorted(result, key=lambda item: item.field)


@dataclass
class SchemaChangePlan:
    entity: str
    proposal: dict
    conflicts: list[TypeChangeConflict] = field(default_factory=list)
    updates: list[AttributeRemoval] = field(default_factory=list)

    def report(self) -> TypeChangeReport:
        updates = sorted(self.updates, key=lambda item: str(item.record.id))
        removals = [
            TypeChangeRemoval(
                id=str(item.record.id),
                name=getattr(item.record, "name", None),
                fields=item.fields,
                values=removed_values(item.record.attributes, item.attributes),
            )
            for item in updates
        ]
        token = None
        if updates and not self.conflicts:
            # Подтверждение привязано к предложенной схеме и актуальному набору данных.
            snapshot = {
                "entity": self.entity,
                "proposal": self.proposal,
                "affected": [
                    {
                        "id": str(item.record.id),
                        "attributes": item.record.attributes,
                        "fields": item.fields,
                    }
                    for item in updates
                ],
            }
            payload = json.dumps(
                snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            )
            token = hashlib.sha256(payload.encode()).hexdigest()
        return TypeChangeReport(
            compatible=not self.conflicts,
            conflicts=self.conflicts,
            removals=removals,
            affected_count=len(updates),
            confirmation_token=token,
        )

    def apply_removals(self, session: AsyncSession, actor: str) -> None:
        for item in self.updates:
            record = item.record
            changes = audit.diff({"attributes": record.attributes}, {"attributes": item.attributes})
            record.attributes = item.attributes
            record.updated_by = actor
            audit.record(
                session,
                entity=self.entity,
                entity_id=record.id,
                action="update",
                actor=actor,
                changes=changes,
            )


def confirmed(report: TypeChangeReport, token: str | None, count: int | None) -> bool:
    if not report.compatible:
        return False
    if token is None and count is None:
        return report.affected_count == 0
    return (
        report.confirmation_token is not None
        and token == report.confirmation_token
        and count == report.affected_count
    )


async def plan_ci_schema_change(
    session: AsyncSession, obj: CIType, schema: dict, *, lock: bool = False
) -> SchemaChangePlan:
    plan = SchemaChangePlan(
        "ci", {"type_id": obj.id, "old_schema": obj.attribute_schema, "schema": schema}
    )
    stmt = select(CI).where(CI.type_id == obj.id, CI.deleted_at.is_(None)).order_by(CI.id)
    if lock:
        stmt = stmt.with_for_update(of=CI)
    for ci in await session.scalars(stmt):
        attributes, removed = prune_removed_attributes(obj.attribute_schema, schema, ci.attributes)
        try:
            validate_ci_attributes(obj.code, schema, attributes)
        except AttributeValidationError as exc:
            plan.conflicts.append(
                TypeChangeConflict(id=str(ci.id), name=ci.name, fields=exc.errors)
            )
        if removed:
            plan.updates.append(AttributeRemoval(ci, attributes, removed))
    return plan
