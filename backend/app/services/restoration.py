"""FR-4, FR-19, FR-21, FR-32: восстановление связей вместе с CI."""

import uuid
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import Role, User
from app.models import CI, CIType, Relation, RelationType
from app.models.relation import MEMBER_OF_ID
from app.schemas import RestoreRelationSkip
from app.services import audit
from app.services.attributes import AttributeValidationError, validate_relation_attributes
from app.services.permissions import require_is_editor
from app.services.relations import lock_endpoints, relation_identity, relation_pair_allowed


@dataclass
class RestoreContext:
    ci: CI
    endpoints: dict[uuid.UUID, CI]
    relation_types: dict[int, RelationType]
    links: list[Relation]


async def historical_is_ids(session: AsyncSession, ci_id: uuid.UUID) -> set[uuid.UUID]:
    return set(
        await session.scalars(
            select(Relation.target_id).where(
                Relation.source_id == ci_id,
                Relation.type_id == MEMBER_OF_ID,
            )
        )
    )


async def load_restore_context(session: AsyncSession, ci_id: uuid.UUID) -> RestoreContext:
    initial = await session.get(CI, ci_id)
    if initial is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    if initial.deleted_at is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, {"code": "ci_not_deleted", "message": "CI уже восстановлен"}
        )
    attached = or_(Relation.source_id == ci_id, Relation.target_id == ci_id)
    links = (await session.scalars(select(Relation).where(attached))).all()
    type_ids = {relation.type_id for relation in links}
    endpoint_ids = (
        {ci_id}
        | {relation.source_id for relation in links}
        | {relation.target_id for relation in links}
    )
    # Сначала типы связей и CI, затем концы графа, затем сами связи.
    relation_types = {
        rtype.id: rtype
        for rtype in await session.scalars(
            select(RelationType)
            .where(RelationType.id.in_(type_ids))
            .order_by(RelationType.id)
            .with_for_update(read=True)
            .execution_options(populate_existing=True)
        )
    }
    await session.scalar(
        select(CIType.id)
        .where(CIType.id == initial.type_id)
        .with_for_update(read=initial.type.code != "information_system")
    )
    endpoints = await lock_endpoints(session, endpoint_ids)
    ci = endpoints[ci_id]
    if ci.deleted_at is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, {"code": "ci_not_deleted", "message": "CI уже восстановлен"}
        )
    links = (
        await session.scalars(
            select(Relation)
            .where(attached)
            .order_by(Relation.created_at.desc(), Relation.id.desc())
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).all()
    return RestoreContext(ci, endpoints, relation_types, list(links))


async def authorize_restore(
    session: AsyncSession, user: User, context: RestoreContext
) -> uuid.UUID | None:
    ci = context.ci
    if ci.type.code == "information_system":
        if not user.has(Role.ADMIN):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Role cmdb-admin required")
        return None
    parent_ids = {
        link.target_id
        for link in context.links
        if link.type_id == MEMBER_OF_ID and link.source_id == ci.id
    }
    if len(parent_ids) != 1:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "membership_conflict",
                "message": "Не удалось однозначно определить исходную ИС",
            },
        )
    is_id = next(iter(parent_ids))
    system = context.endpoints.get(is_id)
    if system is None or system.deleted_at is not None or system.type.code != "information_system":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "membership_system_deleted", "message": "Сначала восстановите ИС"},
        )
    # FR-19: автоматическое восстановление входящих связей требует права на сам CI.
    await require_is_editor(session, user, is_id)
    return is_id


def _invalid_relation(relation: Relation, context: RestoreContext) -> RestoreRelationSkip | None:
    source = context.endpoints.get(relation.source_id)
    target = context.endpoints.get(relation.target_id)
    for endpoint_id, endpoint in ((relation.source_id, source), (relation.target_id, target)):
        if endpoint is None or endpoint.deleted_at is not None:
            return RestoreRelationSkip(
                relation_id=relation.id,
                reason="endpoint_deleted",
                message="Связанный CI удалён",
                related_ci_id=endpoint_id,
            )
    rtype = context.relation_types.get(relation.type_id)
    if rtype is None or not relation_pair_allowed(rtype, source, target):
        return RestoreRelationSkip(
            relation_id=relation.id, reason="invalid_relation", message="Недопустимая пара типов CI"
        )
    try:
        validate_relation_attributes(
            rtype.code, rtype.attribute_schema, rtype.key_attributes, relation.attributes
        )
    except AttributeValidationError as exc:
        return RestoreRelationSkip(
            relation_id=relation.id,
            reason="invalid_relation",
            message="Атрибуты связи не соответствуют текущей схеме или ключам",
            fields=exc.errors,
        )
    return None


def _duplicate_skip(
    relation_id: uuid.UUID, duplicate_id: uuid.UUID, *, membership_conflict: bool = False
) -> RestoreRelationSkip:
    return RestoreRelationSkip(
        relation_id=relation_id,
        reason="membership_conflict" if membership_conflict else "duplicate",
        message="CI уже входит в другую ИС"
        if membership_conflict
        else "Связь с тем же ключом уже действует",
        duplicate_relation_id=duplicate_id,
    )


async def restore_links(
    session: AsyncSession, context: RestoreContext, actor: str, required_is_id: uuid.UUID | None
) -> tuple[list[uuid.UUID], list[RestoreRelationSkip]]:
    membership_sources = {link.source_id for link in context.links if link.type_id == MEMBER_OF_ID}
    memberships = {
        link.source_id: (link.id, link.target_id)
        for link in await session.scalars(
            select(Relation).where(
                Relation.type_id == MEMBER_OF_ID,
                Relation.source_id.in_(membership_sources),
                Relation.deleted_at.is_(None),
            )
        )
    }
    live = {
        relation_identity(link, context.relation_types[link.type_id]): link.id
        for link in context.links
        if link.deleted_at is None
    }
    candidates = [link for link in context.links if link.deleted_at is not None]
    if required_is_id is not None:
        # Членство — обязательная связь. В пределах остальных кандидатов выигрывает новая запись.
        candidates.sort(
            key=lambda link: not (link.type_id == MEMBER_OF_ID and link.source_id == context.ci.id)
        )
    restored = []
    skipped = []
    for link in candidates:
        problem = _invalid_relation(link, context)
        if problem is not None:
            skipped.append(problem)
            continue
        link_id, source_id, target_id = link.id, link.source_id, link.target_id
        is_membership = link.type_id == MEMBER_OF_ID
        rtype = context.relation_types[link.type_id]
        identity = relation_identity(link, rtype)
        if is_membership and source_id in memberships:
            duplicate_id, current_is_id = memberships[source_id]
            skipped.append(
                _duplicate_skip(
                    link_id, duplicate_id, membership_conflict=current_is_id != target_id
                )
            )
            continue
        if identity in live:
            skipped.append(_duplicate_skip(link_id, live[identity]))
            continue
        deleted_at = link.deleted_at.isoformat()
        try:
            # Ошибка отдельной связи не должна отменять восстановление всего CI.
            async with session.begin_nested():
                link.deleted_at = None
                link.updated_by = actor
                audit.record(
                    session,
                    entity="relation",
                    entity_id=link_id,
                    action="restore",
                    actor=actor,
                    changes=audit.diff({"deleted_at": deleted_at}, {"deleted_at": None}),
                )
                await session.flush()
        except IntegrityError:
            stmt = select(Relation).where(
                Relation.type_id == rtype.id,
                Relation.source_id == source_id,
                Relation.deleted_at.is_(None),
            )
            if not is_membership:
                stmt = stmt.where(Relation.target_id == target_id)
            duplicate = next(
                (
                    row
                    for row in await session.scalars(stmt)
                    if is_membership or relation_identity(row, rtype) == identity
                ),
                None,
            )
            if duplicate is not None:
                if is_membership:
                    memberships[source_id] = (duplicate.id, duplicate.target_id)
                else:
                    live[identity] = duplicate.id
                skipped.append(
                    _duplicate_skip(
                        link_id,
                        duplicate.id,
                        membership_conflict=is_membership and duplicate.target_id != target_id,
                    )
                )
                continue
            skipped.append(
                RestoreRelationSkip(
                    relation_id=link_id,
                    reason="invalid_relation",
                    message="Восстановление связи нарушает ограничение БД",
                )
            )
            continue
        restored.append(link_id)
        live[identity] = link_id
        if is_membership:
            memberships[source_id] = (link_id, target_id)
    if (
        required_is_id is not None
        and memberships.get(context.ci.id, (None, None))[1] != required_is_id
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "membership_invalid",
                "message": "Невозможно восстановить обязательное членство CI в ИС",
            },
        )
    return restored, skipped
