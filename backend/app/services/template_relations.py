"""FR-25: запись правил для одного проверенного источника в транзакции применения."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CI, Relation, RelationTemplate, RelationType, TemplateVersion
from app.services import audit
from app.services.attributes import attribute_key, validate_relation_attributes


async def apply_to_source(
    session: AsyncSession, template_id: uuid.UUID, version: int, source_id: uuid.UUID, actor: str
) -> Relation:
    """Вызывается после проверки прав и предварительного просмотра, без commit."""
    template = await session.scalar(
        select(RelationTemplate)
        .where(
            RelationTemplate.id == template_id,
            RelationTemplate.deleted_at.is_(None),
            RelationTemplate.deprecated.is_(False),
        )
        .with_for_update(read=True)
    )
    if template is None:
        raise ValueError("Шаблон недоступен для применения")
    selected = await session.get(TemplateVersion, (template_id, version))
    if selected is None:
        raise ValueError("Версия шаблона не найдена")
    rtype = await session.scalar(
        select(RelationType).where(RelationType.id == template.type_id).with_for_update(read=True)
    )
    # Блокировка источника сериализует создание связи разными шаблонами для одной ВМ.
    source = await session.scalar(
        select(CI).where(CI.id == source_id, CI.deleted_at.is_(None)).with_for_update(of=CI)
    )
    target = await session.get(CI, template.target_id)
    if (
        rtype is None
        or source is None
        or target is None
        or target.deleted_at
        or source.id == target.id
        or source.type.code != "vm"
        or target.type.code != "vm"
        or rtype.code != "network_flow"
    ):
        raise ValueError("Для применения нужны две разные действующие ВМ")
    relation = await session.scalar(
        select(Relation)
        .where(
            Relation.source_id == source_id,
            Relation.target_id == target.id,
            Relation.type_id == rtype.id,
            Relation.deleted_at.is_(None),
        )
        .with_for_update()
    )
    old = relation.attributes if relation else {}
    applied = [
        {**r, "source": "template", "template_id": str(template_id), "template_version": version}
        for r in selected.attributes["rules"]
    ]
    validate_relation_attributes(
        rtype.code, rtype.attribute_schema, rtype.key_attributes, {"rules": applied}
    )
    rules = old.get("rules", [])
    keys = {attribute_key(r, rtype.key_attributes, network_rule=True) for r in rules}
    new = {
        **old,
        "rules": rules
        + [
            r
            for r in applied
            if attribute_key(r, rtype.key_attributes, network_rule=True) not in keys
        ],
    }
    validate_relation_attributes(rtype.code, rtype.attribute_schema, rtype.key_attributes, new)
    creating = relation is None
    if creating:
        relation = Relation(
            source_id=source_id,
            target_id=target.id,
            type_id=rtype.id,
            template_id=template.id,
            created_by=actor,
        )
        session.add(relation)
    elif new == old:
        return relation
    relation.attributes = new
    relation.updated_by = actor
    await session.flush()
    fields = {"attributes": new}
    if creating:
        fields.update(
            template_id=str(template_id),
            source_id=str(source_id),
            target_id=str(target.id),
            type_id=rtype.id,
        )
    audit.record(
        session,
        entity="relation",
        entity_id=relation.id,
        actor=actor,
        source="template",
        action="create" if creating else "update",
        changes=audit.diff({} if creating else {"attributes": old}, fields),
    )
    return relation
