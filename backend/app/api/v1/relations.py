import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.db import get_session
from app.core.security import Role, User, require
from app.models import CI, Relation, RelationTemplate, RelationType
from app.models.relation import MEMBER_OF_ID
from app.schemas import (
    RelationIn,
    RelationOut,
    RelationTypeIn,
    RelationTypeOut,
    RelationTypeUpdate,
    TypeChangeReport,
)
from app.services import audit
from app.services.attributes import (
    AttributeValidationError,
    validate_relation_attributes,
)
from app.services.permissions import require_ci_editor
from app.services.relation_types import plan_relation_type_change, validate_relation_type
from app.services.relations import lock_endpoints, relation_pair_allowed
from app.services.schema_changes import confirmed

router = APIRouter(tags=["relations"])


@router.get("/relation-types", response_model=list[RelationTypeOut])
async def list_relation_types(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.VIEWER))],
):
    return (await session.scalars(select(RelationType).order_by(RelationType.name))).all()


@router.get("/relation-types/{type_id}", response_model=RelationTypeOut)
async def get_relation_type(
    type_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.VIEWER))],
):
    obj = await session.get(RelationType, type_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return obj


@router.post("/relation-types", response_model=RelationTypeOut, status_code=201)
async def create_relation_type(
    data: RelationTypeIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.ADMIN))],
):
    if data.code in {"member_of", "network_flow"}:
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "Зарезервированный тип связи"})
    try:
        await validate_relation_type(
            session, data.code, data.attribute_schema, data.allowed_pairs, data.key_attributes
        )
    except AttributeValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, exc.errors) from exc
    obj = RelationType(**data.model_dump(), created_by=user.username, updated_by=user.username)
    session.add(obj)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "Тип уже существует"}) from exc
    audit.record(
        session,
        entity="relation_type",
        entity_id=obj.id,
        action="create",
        actor=user.username,
        changes=audit.diff({}, data.model_dump()),
    )
    await session.commit()
    return obj


def _relation_patch(data: RelationTypeUpdate) -> dict:
    patch = data.model_dump(exclude_unset=True)
    for field, value in patch.items():
        if value is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {field: "Обязательное поле"})
    return patch


@router.post("/relation-types/{type_id}/preview", response_model=TypeChangeReport)
async def preview_relation_type(
    type_id: int,
    data: RelationTypeUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.ADMIN))],
):
    """Проверяет схему, допустимые пары и ключи на живых связях без записи."""
    obj = await session.get(RelationType, type_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    patch = _relation_patch(data)
    schema = patch.get("attribute_schema", obj.attribute_schema)
    pairs = patch.get("allowed_pairs", obj.allowed_pairs)
    keys = patch.get("key_attributes", obj.key_attributes)
    try:
        await validate_relation_type(session, obj.code, schema, pairs, keys, lock_pairs=False)
    except AttributeValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, exc.errors) from exc
    changes = audit.diff({key: getattr(obj, key) for key in patch}, patch)
    if not changes.keys() & {"attribute_schema", "allowed_pairs", "key_attributes"}:
        return TypeChangeReport(compatible=True)
    return (await plan_relation_type_change(session, obj, schema, pairs, keys)).report()


@router.patch("/relation-types/{type_id}", response_model=RelationTypeOut)
async def update_relation_type(
    type_id: int,
    data: RelationTypeUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.ADMIN))],
    confirmation_token: Annotated[
        str | None, Query(description="Токен из отчёта предпросмотра")
    ] = None,
    confirm_removed_count: Annotated[
        int | None,
        Query(ge=0, description="Число связей, в которых подтверждено удаление значений"),
    ] = None,
):
    """Повторно проверяет конфигурацию и применяет подтверждённые удаления атомарно."""
    obj = await session.scalar(
        select(RelationType).where(RelationType.id == type_id).with_for_update()
    )
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    patch = _relation_patch(data)
    changes = audit.diff({k: getattr(obj, k) for k in patch}, patch)
    if not changes:
        return obj
    schema = patch.get("attribute_schema", obj.attribute_schema)
    pairs = patch.get("allowed_pairs", obj.allowed_pairs)
    keys = patch.get("key_attributes", obj.key_attributes)
    try:
        await validate_relation_type(session, obj.code, schema, pairs, keys)
    except AttributeValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, exc.errors) from exc
    plan = None
    if changes.keys() & {"attribute_schema", "allowed_pairs", "key_attributes"}:
        plan = await plan_relation_type_change(session, obj, schema, pairs, keys, lock=True)
        report = plan.report()
        if not confirmed(report, confirmation_token, confirm_removed_count):
            raise HTTPException(status.HTTP_409_CONFLICT, report.model_dump())
    for field in changes:
        setattr(obj, field, patch[field])
        if field == "attribute_schema":
            flag_modified(obj, field)
    obj.updated_by = user.username
    try:
        if plan is not None:
            # Сначала БД пересчитывает ключи по новой конфигурации, затем удаляем старые поля.
            await session.flush()
            plan.apply_removals(session, user.username)
        audit.record(
            session,
            entity="relation_type",
            entity_id=type_id,
            action="update",
            actor=user.username,
            changes=changes,
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Изменение типа конфликтует с действующими связями"
        ) from exc
    return obj


@router.delete("/relation-types/{type_id}", status_code=204)
async def delete_relation_type(
    type_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.ADMIN))],
):
    obj = await session.scalar(
        select(RelationType).where(RelationType.id == type_id).with_for_update()
    )
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    if obj.is_system:
        raise HTTPException(status.HTTP_409_CONFLICT, "Встроенный тип нельзя удалить")
    for model in (Relation, RelationTemplate):
        if (
            await session.scalar(select(model.id).where(model.type_id == type_id).limit(1))
            is not None
        ):
            raise HTTPException(status.HTTP_409_CONFLICT, "Тип используется связями или шаблонами")
    fields = RelationTypeOut.model_validate(obj).model_dump()
    await session.delete(obj)
    audit.record(
        session,
        entity="relation_type",
        entity_id=type_id,
        action="delete",
        actor=user.username,
        changes=audit.diff(fields, {}),
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Тип используется") from exc


@router.get("/relations", response_model=list[RelationOut])
async def list_relations(
    ci_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.VIEWER))],
):
    """Все входящие и исходящие связи CI."""
    stmt = select(Relation).where(
        Relation.deleted_at.is_(None),
        or_(Relation.source_id == ci_id, Relation.target_id == ci_id),
    )
    return (await session.scalars(stmt)).all()


@router.post("/relations", response_model=RelationOut, status_code=201)
async def create_relation(
    data: RelationIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.EDITOR))],
):
    rtype = await session.scalar(
        select(RelationType).where(RelationType.id == data.type_id).with_for_update(read=True)
    )
    endpoint_ids = {data.source_id, data.target_id}
    if not user.has(Role.ADMIN):
        source_is_id = await session.scalar(
            select(Relation.target_id).where(
                Relation.source_id == data.source_id,
                Relation.type_id == MEMBER_OF_ID,
                Relation.deleted_at.is_(None),
            )
        )
        if source_is_id is not None:
            endpoint_ids.add(source_is_id)
    endpoints = await lock_endpoints(session, endpoint_ids)
    source = endpoints.get(data.source_id)
    target = endpoints.get(data.target_id)
    if rtype is None or source is None or target is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown relation type or CI")
    if source.deleted_at or target.deleted_at:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "CI is deleted")
    if data.source_id == data.target_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Self-link is not allowed")
    # FR-21: членство создаётся только одновременно с самим CI.
    if rtype.id == MEMBER_OF_ID:
        raise HTTPException(status.HTTP_409_CONFLICT, "Членство CI в ИС нельзя изменить")
    await require_ci_editor(session, user, source)
    if not relation_pair_allowed(rtype, source, target):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"{rtype.code} is not allowed between {source.type.code} and {target.type.code}",
        )
    try:
        validate_relation_attributes(
            rtype.code, rtype.attribute_schema, rtype.key_attributes, data.attributes
        )
        if rtype.code == "network_flow":
            if any(rule["source"] == "template" for rule in data.attributes["rules"]):
                raise AttributeValidationError(
                    {"rules": "Источник template задаётся при применении шаблона"}
                )
    except AttributeValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, exc.errors) from exc
    rel = Relation(**data.model_dump(), created_by=user.username, updated_by=user.username)
    session.add(rel)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Relation already exists") from exc
    audit.record(
        session,
        entity="relation",
        entity_id=rel.id,
        action="create",
        actor=user.username,
        changes=audit.diff(
            {},
            {
                **data.model_dump(exclude={"source_id", "target_id"}),
                "source_id": str(data.source_id),
                "target_id": str(data.target_id),
            },
        ),
    )
    await session.commit()
    return rel


@router.delete("/relations/{relation_id}", status_code=204)
async def delete_relation(
    relation_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.EDITOR))],
):
    rel = await session.get(Relation, relation_id)
    if rel is None or rel.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    source = await session.scalar(
        select(CI).where(CI.id == rel.source_id, CI.deleted_at.is_(None)).with_for_update(of=CI)
    )
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    await require_ci_editor(session, user, source)
    rel = await session.scalar(
        select(Relation)
        .where(Relation.id == relation_id, Relation.deleted_at.is_(None))
        .with_for_update()
    )
    if rel is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    if rel.type_id == MEMBER_OF_ID:
        raise HTTPException(status.HTTP_409_CONFLICT, "Членство CI в ИС нельзя изменить")
    rel.deleted_at = datetime.now(UTC)
    rel.updated_by = user.username
    audit.record(
        session,
        entity="relation",
        entity_id=rel.id,
        action="delete",
        actor=user.username,
        changes=audit.diff({"deleted_at": None}, {"deleted_at": rel.deleted_at.isoformat()}),
    )
    await session.commit()
