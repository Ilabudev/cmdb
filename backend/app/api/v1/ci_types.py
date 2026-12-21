from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.db import get_session
from app.core.security import Role, User, require
from app.models import CI, CIType, RelationType
from app.schemas import CITypeIn, CITypeOut, CITypeUpdate, TypeChangeReport
from app.services import audit
from app.services.attributes import (
    AttributeValidationError,
    check_schema,
    json_values_equal,
)
from app.services.schema_changes import confirmed, plan_ci_schema_change

router = APIRouter(prefix="/ci-types", tags=["ci-types"])


@router.get("", response_model=list[CITypeOut])
async def list_types(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.VIEWER))],
):
    return (await session.scalars(select(CIType).order_by(CIType.name))).all()


@router.get("/{type_id}", response_model=CITypeOut)
async def get_type(
    type_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.VIEWER))],
):
    if (obj := await session.get(CIType, type_id)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return obj


@router.post("", response_model=CITypeOut, status_code=status.HTTP_201_CREATED)
async def create_type(
    data: CITypeIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.ADMIN))],
):
    try:
        check_schema(data.attribute_schema)
    except AttributeValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, exc.errors) from exc
    obj = CIType(**data.model_dump(), created_by=user.username, updated_by=user.username)
    session.add(obj)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "Тип уже существует"}) from exc
    audit.record(
        session,
        entity="ci_type",
        entity_id=obj.id,
        action="create",
        actor=user.username,
        changes=audit.diff({}, data.model_dump()),
    )
    await session.commit()
    return obj


def _type_patch(data: CITypeUpdate) -> dict:
    patch = data.model_dump(exclude_unset=True)
    for field in ("name", "attribute_schema"):
        if field in patch and patch[field] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {field: "Обязательное поле"})
    if "attribute_schema" in patch:
        try:
            check_schema(patch["attribute_schema"])
        except AttributeValidationError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, exc.errors) from exc
    return patch


@router.post("/{type_id}/preview", response_model=TypeChangeReport)
async def preview_type(
    type_id: int,
    data: CITypeUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.ADMIN))],
):
    """Проверяет предложенную схему на живых CI без записи и блокировки строк."""
    obj = await session.get(CIType, type_id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    patch = _type_patch(data)
    schema = patch.get("attribute_schema", obj.attribute_schema)
    if json_values_equal(schema, obj.attribute_schema):
        return TypeChangeReport(compatible=True)
    return (await plan_ci_schema_change(session, obj, schema)).report()


@router.patch("/{type_id}", response_model=CITypeOut)
async def update_type(
    type_id: int,
    data: CITypeUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.ADMIN))],
    confirmation_token: Annotated[
        str | None, Query(description="Токен из отчёта предпросмотра")
    ] = None,
    confirm_removed_count: Annotated[
        int | None, Query(ge=0, description="Число CI, в которых подтверждено удаление значений")
    ] = None,
):
    """Повторно проверяет схему и применяет подтверждённые удаления атомарно."""
    obj = await session.scalar(select(CIType).where(CIType.id == type_id).with_for_update())
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    patch = _type_patch(data)
    changes = audit.diff({k: getattr(obj, k) for k in patch}, patch)
    if not changes:
        return obj
    if "attribute_schema" in changes:
        plan = await plan_ci_schema_change(session, obj, patch["attribute_schema"], lock=True)
        report = plan.report()
        if not confirmed(report, confirmation_token, confirm_removed_count):
            raise HTTPException(status.HTTP_409_CONFLICT, report.model_dump())
        plan.apply_removals(session, user.username)
    for field in changes:
        setattr(obj, field, patch[field])
        if field == "attribute_schema":
            flag_modified(obj, field)
    obj.updated_by = user.username
    audit.record(
        session,
        entity="ci_type",
        entity_id=obj.id,
        action="update",
        actor=user.username,
        changes=changes,
    )
    await session.commit()
    return obj


@router.delete("/{type_id}", status_code=204)
async def delete_type(
    type_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.ADMIN))],
):
    obj = await session.scalar(select(CIType).where(CIType.id == type_id).with_for_update())
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    if obj.is_system:
        raise HTTPException(status.HTTP_409_CONFLICT, "Встроенный тип нельзя удалить")
    if await session.scalar(select(CI.id).where(CI.type_id == type_id).limit(1)) is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Тип используется конфигурационными единицами"
        )
    if (
        await session.scalar(
            select(RelationType.id)
            .where(
                or_(
                    RelationType.allowed_pairs.contains([{"source": obj.code}]),
                    RelationType.allowed_pairs.contains([{"target": obj.code}]),
                )
            )
            .limit(1)
        )
        is not None
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, "Тип указан в допустимых парах связей")
    fields = CITypeOut.model_validate(obj).model_dump()
    await session.delete(obj)
    audit.record(
        session,
        entity="ci_type",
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
