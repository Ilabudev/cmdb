"""FR-7, FR-32: проверка конфигурации типа связи."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CI, CIType, Relation, RelationType
from app.schemas import TypeChangeConflict
from app.services.attributes import (
    AttributeValidationError,
    attribute_key,
    check_schema,
    prune_removed_attributes,
    validate_attributes,
    validate_relation_attributes,
)
from app.services.schema_changes import AttributeRemoval, SchemaChangePlan


async def validate_relation_type(
    session: AsyncSession,
    code: str,
    schema: dict,
    pairs: list[dict],
    keys: list[str],
    *,
    lock_pairs: bool = True,
) -> None:
    check_schema(schema)
    if code == "member_of":
        if pairs != [{"source": "*", "target": "information_system"}] or keys:
            raise AttributeValidationError(
                {"allowed_pairs": "Членство CI в ИС имеет фиксированные пары и ключ"}
            )
        validate_attributes(schema, {})
        return

    if code == "network_flow" and pairs != [{"source": "vm", "target": "vm"}]:
        raise AttributeValidationError(
            {"allowed_pairs": "Сетевые взаимодействия допустимы только между ВМ"}
        )

    referenced_codes = {value for pair in pairs for value in pair.values()}
    stmt = select(CIType.code).where(CIType.code.in_(referenced_codes)).order_by(CIType.code)
    if lock_pairs:
        stmt = stmt.with_for_update(read=True)
    codes = set(await session.scalars(stmt))
    seen = set()
    errors = {}
    for index, pair in enumerate(pairs):
        if pair.keys() != {"source", "target"} or not set(pair.values()) <= codes:
            errors[f"allowed_pairs.{index}"] = "Укажите существующие типы источника и цели"
            continue
        value = (pair["source"], pair["target"])
        if value in seen:
            errors[f"allowed_pairs.{index}"] = "Повтор допустимой пары"
        seen.add(value)

    properties = schema.get("properties", {})
    if code == "network_flow":
        rules = properties.get("rules", {})
        items = rules.get("items", {}) if isinstance(rules, dict) else {}
        properties = items.get("properties", {}) if isinstance(items, dict) else {}
    if len(set(keys)) != len(keys) or any(
        key not in properties or properties[key] is False for key in keys
    ):
        errors["key_attributes"] = "Ключевые атрибуты должны быть уникальны и описаны в схеме"
    if errors:
        raise AttributeValidationError(errors)


async def plan_relation_type_change(
    session: AsyncSession,
    obj: RelationType,
    schema: dict,
    pairs: list[dict],
    keys: list[str],
    *,
    lock: bool = False,
) -> SchemaChangePlan:
    """FR-6, FR-32: проверяет удаление полей, схему, пары и ключи живых связей."""
    plan = SchemaChangePlan(
        "relation",
        {
            "type_id": obj.id,
            "old_schema": obj.attribute_schema,
            "schema": schema,
            "old_pairs": obj.allowed_pairs,
            "pairs": pairs,
            "old_keys": obj.key_attributes,
            "keys": keys,
        },
    )
    ci_types = dict(
        (
            await session.execute(select(CI.id, CIType.code).join(CIType, CIType.id == CI.type_id))
        ).all()
    )
    errors_by_id: dict[str, dict[str, str]] = {}
    key_groups: dict[tuple, list[str]] = {}
    stmt = (
        select(Relation)
        .where(Relation.type_id == obj.id, Relation.deleted_at.is_(None))
        .order_by(Relation.id)
    )
    if lock:
        stmt = stmt.with_for_update()
    for relation in await session.scalars(stmt):
        relation_id = str(relation.id)
        attributes, removed = prune_removed_attributes(
            obj.attribute_schema, schema, relation.attributes
        )
        errors: dict[str, str] = {}
        pair = {"source": ci_types[relation.source_id], "target": ci_types[relation.target_id]}
        if obj.code != "member_of" and pairs and pair not in pairs:
            errors["allowed_pairs"] = "Недопустимая пара типов CI"
        try:
            validate_relation_attributes(obj.code, schema, keys, attributes)
            if obj.code not in {"network_flow", "member_of"}:
                key = (
                    relation.source_id,
                    relation.target_id,
                    attribute_key(attributes, keys),
                )
                key_groups.setdefault(key, []).append(relation_id)
        except AttributeValidationError as exc:
            errors.update(exc.errors)
        if errors:
            errors_by_id[relation_id] = errors
        if removed:
            plan.updates.append(AttributeRemoval(relation, attributes, removed))
    for group in key_groups.values():
        if len(group) > 1:
            for relation_id in group:
                duplicate_id = group[1] if relation_id == group[0] else group[0]
                errors_by_id.setdefault(relation_id, {})["key_attributes"] = (
                    f"Дубль связи {duplicate_id}"
                )
    plan.conflicts = [
        TypeChangeConflict(id=relation_id, fields=errors)
        for relation_id, errors in sorted(errors_by_id.items())
    ]
    return plan
