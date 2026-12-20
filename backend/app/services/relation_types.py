"""FR-7, FR-32: проверка конфигурации типа связи."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CI, CIType, Relation, RelationType
from app.services.attributes import (
    AttributeValidationError,
    attribute_key,
    check_schema,
    removed_attribute_paths,
    validate_attributes,
    validate_relation_attributes,
)


async def validate_relation_type(
    session: AsyncSession, code: str, schema: dict, pairs: list[dict], keys: list[str]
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
    codes = set(
        await session.scalars(
            select(CIType.code)
            .where(CIType.code.in_(referenced_codes))
            .order_by(CIType.code)
            .with_for_update(read=True)
        )
    )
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


async def relation_type_conflicts(
    session: AsyncSession, obj: RelationType, schema: dict, pairs: list[dict], keys: list[str]
) -> list[dict]:
    """FR-6, FR-32: не применяем несовместимые схемы, пары и ключи к живым связям."""
    ci_types = dict(
        (
            await session.execute(select(CI.id, CIType.code).join(CIType, CIType.id == CI.type_id))
        ).all()
    )
    conflicts = []
    seen = {}
    for relation in await session.scalars(
        select(Relation).where(Relation.type_id == obj.id, Relation.deleted_at.is_(None))
    ):
        errors = {
            field: "Удаление заполненного поля требует подтверждения"
            for field in removed_attribute_paths(obj.attribute_schema, schema, relation.attributes)
        }
        pair = {"source": ci_types[relation.source_id], "target": ci_types[relation.target_id]}
        if obj.code != "member_of" and pairs and pair not in pairs:
            errors["allowed_pairs"] = "Недопустимая пара типов CI"
        try:
            validate_relation_attributes(obj.code, schema, keys, relation.attributes)
            if obj.code not in {"network_flow", "member_of"}:
                key = (
                    relation.source_id,
                    relation.target_id,
                    attribute_key(relation.attributes, keys),
                )
                if key in seen:
                    errors["key_attributes"] = f"Дубль связи {seen[key]}"
                else:
                    seen[key] = relation.id
        except AttributeValidationError as exc:
            errors.update(exc.errors)
        if errors:
            conflicts.append({"id": str(relation.id), "fields": errors})
    return conflicts
