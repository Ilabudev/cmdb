import re
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.core.db import get_session
from app.core.security import Role, User, require
from app.models import CI, CIStatus, CIType, ISEditor, Relation
from app.models.relation import MEMBER_OF_ID
from app.schemas import (
    AuditEventOut,
    CIIn,
    CIOut,
    CIRestoreOut,
    CISearchMode,
    CISortField,
    CIUpdate,
    DeletedCIOut,
    Direction,
    Graph,
    ISEditorIn,
    ISEditorOut,
    Page,
    SortDirection,
)
from app.services import audit, graph
from app.services.attributes import AttributeValidationError, validate_ci_attributes
from app.services.ci_search import attribute_conditions, exact_ip, exact_name, search_condition
from app.services.permissions import require_ci_editor, require_is_editor
from app.services.restoration import (
    authorize_restore,
    historical_is_ids,
    load_restore_context,
    restore_links,
)

router = APIRouter(prefix="/cis", tags=["cis"])

_AUDITED = ("type_id", "name", "status", "itsm_key", "owner", "description", "tags", "attributes")
_MEMBERSHIP_BATCH_SIZE = 1000


def _snapshot(ci: CI) -> dict:
    return {k: getattr(ci, k) for k in _AUDITED}


async def _get_alive(session: AsyncSession, ci_id: uuid.UUID, *, lock: bool = False) -> CI:
    stmt = select(CI).where(CI.id == ci_id, CI.deleted_at.is_(None))
    if lock:
        stmt = stmt.with_for_update(of=CI).execution_options(populate_existing=True)
    ci = await session.scalar(stmt)
    if ci is None or ci.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return ci


async def _ci_outputs(
    session: AsyncSession, items: Sequence[CI], *, deleted: bool = False
) -> list[CIOut]:
    if not items:
        return []
    memberships: dict[uuid.UUID, set[uuid.UUID]] = {}
    # FR-15: экспорт всей выборки может превысить лимит параметров asyncpg.
    for offset in range(0, len(items), _MEMBERSHIP_BATCH_SIZE):
        batch = items[offset : offset + _MEMBERSHIP_BATCH_SIZE]
        rows = await session.execute(
            select(Relation.source_id, Relation.target_id).where(
                Relation.source_id.in_([ci.id for ci in batch]),
                Relation.type_id == MEMBER_OF_ID,
                Relation.deleted_at.is_not(None) if deleted else Relation.deleted_at.is_(None),
            )
        )
        for source, target in rows:
            memberships.setdefault(source, set()).add(target)
    return [
        CIOut.model_validate(ci).model_copy(
            update={
                "is_id": next(iter(memberships[ci.id]))
                if len(memberships.get(ci.id, ())) == 1
                else None
            }
        )
        for ci in items
    ]


async def _ci_output(session: AsyncSession, ci: CI) -> CIOut:
    return (await _ci_outputs(session, [ci]))[0]


def _ci_integrity_error(exc: IntegrityError) -> HTTPException:
    constraint = getattr(exc.orig, "constraint_name", None) or getattr(
        exc.orig.__cause__, "constraint_name", None
    )
    if constraint == "uq_cis_itsm_key_alive":
        return HTTPException(status.HTTP_409_CONFLICT, {"itsm_key": "Ключ ITSM уже используется"})
    if constraint == "uq_cis_type_name_alive":
        return HTTPException(status.HTTP_409_CONFLICT, {"name": "Имя CI уже используется"})
    return HTTPException(status.HTTP_409_CONFLICT, "CI already exists")


def _validate(ci_type: CIType, attributes: dict) -> None:
    try:
        validate_ci_attributes(ci_type.code, ci_type.attribute_schema, attributes)
    except AttributeValidationError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, {"attributes": exc.errors}
        ) from exc


async def _validate_system_code(
    session: AsyncSession, type_id: int, code: object, exclude_id: uuid.UUID | None = None
) -> None:
    # FR-20: код ИС уникален среди живых ИС. Изменения сериализует блокировка типа.
    if not isinstance(code, str) or not code.strip():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, {"attributes": {"code": "Обязательное поле"}}
        )
    stmt = select(CI.id).where(
        CI.type_id == type_id, CI.deleted_at.is_(None), CI.attributes["code"].astext == code
    )
    if exclude_id is not None:
        stmt = stmt.where(CI.id != exclude_id)
    if await session.scalar(stmt.limit(1)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, {"attributes": {"code": "Код ИС уже занят"}})


async def _vm_name(
    session: AsyncSession, type_id: int, name: str, exclude_id: uuid.UUID | None = None
) -> str:
    # FR-1: DNS-имена ВМ регистронезависимы; нормализуем абсолютную запись с точкой.
    normalized = name.removesuffix(".").lower()
    if len(normalized) > 253 or any(
        not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in normalized.split(".")
    ):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, {"name": "Укажите допустимое DNS-имя"}
        )
    # Учитываем и записи, созданные до нормализации имён в API.
    stmt = select(CI.id).where(
        CI.type_id == type_id,
        CI.deleted_at.is_(None),
        func.lower(func.rtrim(CI.name, ".")) == normalized,
    )
    if exclude_id is not None:
        stmt = stmt.where(CI.id != exclude_id)
    if await session.scalar(stmt.limit(1)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, {"name": "DNS-имя ВМ уже используется"})
    return normalized


async def _validate_ci_patch(
    session: AsyncSession, ci: CI, patch: dict, *, restoring: bool = False
) -> None:
    for field in ("name", "status", "tags", "attributes"):
        if field in patch and patch[field] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {field: "Обязательное поле"})
    if ci.type.code == "vm" and (restoring or "name" in patch):
        patch["name"] = await _vm_name(session, ci.type_id, patch.get("name", ci.name), ci.id)
    if restoring or "attributes" in patch:
        attributes = patch.get("attributes", ci.attributes)
        _validate(ci.type, attributes)
        if ci.type.code == "information_system":
            await _validate_system_code(session, ci.type_id, attributes.get("code"), ci.id)


def ci_selection(
    *,
    type_id: list[int] | None = None,
    status_: list[CIStatus] | None = None,
    is_id: list[uuid.UUID] | None = None,
    owner: list[str] | None = None,
    tag: list[str] | None = None,
    q: str | None = None,
    search_mode: CISearchMode = "name_description",
    name: str | None = None,
    ip: str | None = None,
    itsm_key: str | None = None,
    attribute_filters: str | None = None,
    sort_by: CISortField = "name",
    sort_direction: SortDirection = "asc",
    deleted: bool = False,
):
    """FR-2, FR-15: одна выборка для реестра и экспорта."""
    stmt = select(CI).join(CIType, CIType.id == CI.type_id)
    stmt = stmt.where(CI.deleted_at.is_not(None) if deleted else CI.deleted_at.is_(None))
    if type_id:
        stmt = stmt.where(CI.type_id.in_(type_id))
    if status_:
        stmt = stmt.where(CI.status.in_(status_))
    if is_id:
        members = select(Relation.source_id).where(
            Relation.type_id == MEMBER_OF_ID,
            Relation.target_id.in_(is_id),
            Relation.deleted_at.is_not(None) if deleted else Relation.deleted_at.is_(None),
        )
        stmt = stmt.where(CI.id.in_(members))
    if owner:
        stmt = stmt.where(CI.owner.in_(owner))
    if tag:
        stmt = stmt.where(CI.tags.overlap(tag))
    if q:
        stmt = stmt.where(search_condition(q, search_mode))
    if name is not None:
        stmt = stmt.where(exact_name(name))
    if ip is not None:
        stmt = stmt.where(exact_ip(ip))
    if itsm_key is not None:
        stmt = stmt.where(CI.itsm_key == itsm_key)
    stmt = stmt.where(*attribute_conditions(attribute_filters))
    sort_column = {
        "name": func.lower(CI.name),
        "type": func.lower(CIType.name),
        "status": CI.status,
        "updated_at": CI.updated_at,
    }[sort_by]
    order = sort_column.desc() if sort_direction == "desc" else sort_column.asc()
    return stmt.order_by(order, CI.id)


@router.get("", response_model=Page[CIOut])
async def list_cis(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.VIEWER))],
    type_id: Annotated[list[int] | None, Query()] = None,
    status_: Annotated[list[CIStatus] | None, Query(alias="status")] = None,
    is_id: Annotated[list[uuid.UUID] | None, Query()] = None,
    owner: Annotated[list[str] | None, Query()] = None,
    tag: Annotated[list[str] | None, Query()] = None,
    q: str | None = None,
    search_mode: CISearchMode = "name_description",
    name: Annotated[str | None, Query(min_length=1, max_length=255)] = None,
    ip: Annotated[str | None, Query(min_length=1)] = None,
    itsm_key: Annotated[str | None, Query(min_length=1, max_length=255)] = None,
    attribute_filters: Annotated[
        str | None,
        Query(description='JSON-массив фильтров: [{"field":"ram_gb","op":"range","minimum":4}]'),
    ] = None,
    sort_by: CISortField = "name",
    sort_direction: SortDirection = "asc",
    limit: Annotated[int, Query(description="Размер страницы: 25, 50 или 100")] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    deleted: bool = False,
):
    """FR-2: И между полями, ИЛИ между выбранными значениями одного поля."""
    if limit not in {25, 50, 100}:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, {"limit": "Допустимы 25, 50 или 100"}
        )
    stmt = ci_selection(
        type_id=type_id,
        status_=status_,
        is_id=is_id,
        owner=owner,
        tag=tag,
        q=q,
        search_mode=search_mode,
        name=name,
        ip=ip,
        itsm_key=itsm_key,
        attribute_filters=attribute_filters,
        sort_by=sort_by,
        sort_direction=sort_direction,
        deleted=deleted,
    )
    total = await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    items = (await session.scalars(stmt.limit(limit).offset(offset))).all()
    return Page(
        items=await _ci_outputs(session, items, deleted=deleted),
        total=total or 0,
        limit=limit,
        offset=offset,
    )


@router.get("/{ci_id}", response_model=CIOut)
async def get_ci(
    ci_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.VIEWER))],
):
    return await _ci_output(session, await _get_alive(session, ci_id))


@router.get("/{ci_id}/history", response_model=list[AuditEventOut])
async def ci_history(
    ci_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.VIEWER))],
    entity: str | None = None,
    actor: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """FR-17: история CI, его входящих и исходящих связей и перечня УЗ ИС."""
    if await session.scalar(select(CI.id).where(CI.id == ci_id)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return await audit.list_events(
        session,
        ci_id=ci_id,
        entity=entity,
        actor=actor,
        since=since,
        until=until,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=CIOut, status_code=status.HTTP_201_CREATED)
async def create_ci(
    data: CIIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.EDITOR))],
):
    if (ci_type := await session.get(CIType, data.type_id)) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {"type_id": "Unknown type"})
    # FR-6: создание CI и изменение схемы типа сериализуются до проверки атрибутов.
    locked_type = await session.scalar(
        select(CIType.id)
        .where(CIType.id == ci_type.id)
        .with_for_update(read=ci_type.code != "information_system")
    )
    if locked_type is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {"type_id": "Unknown type"})
    await session.refresh(ci_type)
    # FR-20, FR-21: ИС создаёт admin, остальные CI создаются только внутри живой ИС.
    if ci_type.code == "information_system":
        if not user.has(Role.ADMIN):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Role cmdb-admin required")
        if data.is_id is not None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "ИС не может входить в ИС")
    else:
        if data.is_id is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, {"is_id": "Обязательное поле"}
            )
        system = await _get_alive(session, data.is_id, lock=True)
        if system.type.code != "information_system":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {"is_id": "Укажите ИС"})
        await require_is_editor(session, user, system.id)
    _validate(ci_type, data.attributes)
    if ci_type.code == "information_system":
        await _validate_system_code(session, ci_type.id, data.attributes.get("code"))
    fields = data.model_dump(exclude={"is_id"})
    if ci_type.code == "vm":
        fields["name"] = await _vm_name(session, ci_type.id, data.name)
    ci = CI(**fields, created_by=user.username, updated_by=user.username)
    session.add(ci)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise _ci_integrity_error(exc) from exc
    audit.record(
        session,
        entity="ci",
        entity_id=ci.id,
        action="create",
        actor=user.username,
        changes=audit.diff({}, _snapshot(ci)),
    )
    if data.is_id is not None:
        membership = Relation(
            type_id=MEMBER_OF_ID,
            source_id=ci.id,
            target_id=data.is_id,
            created_by=user.username,
            updated_by=user.username,
        )
        session.add(membership)
        await session.flush()
        audit.record(
            session,
            entity="relation",
            entity_id=membership.id,
            action="create",
            actor=user.username,
            changes=audit.diff(
                {},
                {
                    "type_id": MEMBER_OF_ID,
                    "source_id": str(ci.id),
                    "target_id": str(data.is_id),
                },
            ),
        )
    result = CIOut.model_validate(ci).model_copy(update={"is_id": data.is_id})
    await session.commit()
    return result


@router.patch("/{ci_id}", response_model=CIOut)
async def update_ci(
    ci_id: uuid.UUID,
    data: CIUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.EDITOR))],
):
    """NFR-9: сохраняет CI только при совпадении timestamp с актуальной записью."""
    patch = data.model_dump(exclude_unset=True, exclude={"updated_at"})
    if "attributes" in patch:
        # Порядок блокировок совпадает с созданием ИС: сначала тип, затем CI.
        ci_type = await session.scalar(
            select(CIType).join(CI, CI.type_id == CIType.id).where(CI.id == ci_id)
        )
        if ci_type is not None:
            await session.scalar(
                select(CIType.id)
                .where(CIType.id == ci_type.id)
                .with_for_update(read=ci_type.code != "information_system")
            )
            await session.refresh(ci_type)
    # Проверка timestamp и последующий UPDATE идут под блокировкой одной строки.
    ci = await session.scalar(
        select(CI)
        .where(CI.id == ci_id)
        .with_for_update(of=CI)
        .execution_options(populate_existing=True)
    )
    if ci is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    if ci.deleted_at is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, {"code": "ci_deleted", "message": "CI удалён"}
        )
    await require_ci_editor(session, user, ci)
    if ci.updated_at != data.updated_at:
        current = await _ci_output(session, ci)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "ci_conflict",
                "message": "Запись изменена другим пользователем",
                "current": current.model_dump(mode="json"),
            },
        )
    await _validate_ci_patch(session, ci, patch)
    changes = audit.diff({k: getattr(ci, k) for k in patch}, patch)
    # FR-16: не изменяем автора, время или версию при сохранении без правок.
    if not changes:
        return await _ci_output(session, ci)
    for field in changes:
        setattr(ci, field, patch[field])
        if field == "attributes":
            # JSONB различает true и 1, хотя словари Python считают их равными.
            flag_modified(ci, field)
    ci.updated_by = user.username
    audit.record(
        session,
        entity="ci",
        entity_id=ci.id,
        action="update",
        actor=user.username,
        changes=changes,
    )
    try:
        await session.flush()
        await session.refresh(ci)
        result = await _ci_output(session, ci)
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _ci_integrity_error(exc) from exc
    return result


@router.delete("/{ci_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_ci(
    ci_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.EDITOR))],
):
    ci = await _get_alive(session, ci_id, lock=True)
    await require_ci_editor(session, user, ci)
    if ci.type.code == "information_system":
        member = await session.scalar(
            select(Relation.id)
            .join(CI, CI.id == Relation.source_id)
            .where(
                Relation.target_id == ci_id,
                Relation.type_id == MEMBER_OF_ID,
                Relation.deleted_at.is_(None),
                CI.deleted_at.is_(None),
            )
            .limit(1)
        )
        if member is not None:
            raise HTTPException(status.HTTP_409_CONFLICT, "ИС содержит действующие CI")
    now = datetime.now(UTC)
    ci.deleted_at = now
    ci.updated_by = user.username
    # FR-4: связи удалённого CI тоже помечаются удалёнными
    relations = await session.scalars(
        select(Relation)
        .where(Relation.deleted_at.is_(None))
        .where(or_(Relation.source_id == ci_id, Relation.target_id == ci_id))
        .order_by(Relation.id)
        .with_for_update()
    )
    changes = audit.diff({"deleted_at": None}, {"deleted_at": now.isoformat()})
    for relation in relations:
        relation.deleted_at = now
        relation.updated_by = user.username
        audit.record(
            session,
            entity="relation",
            entity_id=relation.id,
            action="delete",
            actor=user.username,
            changes=changes,
        )
    audit.record(
        session, entity="ci", entity_id=ci.id, action="delete", actor=user.username, changes=changes
    )
    await session.commit()


@router.get("/{ci_id}/deleted", response_model=DeletedCIOut)
async def get_deleted_ci(
    ci_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.VIEWER))],
):
    """FR-4: данные удалённого CI для формы восстановления."""
    ci = await session.scalar(select(CI).where(CI.id == ci_id, CI.deleted_at.is_not(None)))
    if ci is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    parents = await historical_is_ids(session, ci.id)
    is_id = next(iter(parents)) if len(parents) == 1 else None
    return DeletedCIOut.model_validate(ci).model_copy(update={"is_id": is_id})


@router.post("/{ci_id}/restore", response_model=CIRestoreOut)
async def restore_ci(
    ci_id: uuid.UUID,
    data: CIUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.EDITOR))],
):
    """FR-4: восстанавливает CI, исправления полей и допустимые связи в одной транзакции."""
    context = await load_restore_context(session, ci_id)
    ci = context.ci
    is_id = await authorize_restore(session, user, context)
    if ci.updated_at != data.updated_at:
        current = DeletedCIOut.model_validate(ci).model_copy(update={"is_id": is_id})
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "ci_conflict",
                "message": "Запись изменена другим пользователем",
                "current": current.model_dump(mode="json"),
            },
        )
    patch = data.model_dump(exclude_unset=True, exclude={"updated_at"})
    await _validate_ci_patch(session, ci, patch, restoring=True)
    old = {**_snapshot(ci), "deleted_at": ci.deleted_at.isoformat()}
    changes = audit.diff({k: getattr(ci, k) for k in patch}, patch)
    for field in changes:
        setattr(ci, field, patch[field])
        if field == "attributes":
            flag_modified(ci, field)
    ci.deleted_at = None
    ci.updated_by = user.username
    audit.record(
        session,
        entity="ci",
        entity_id=ci.id,
        action="restore",
        actor=user.username,
        changes=audit.diff(old, {**_snapshot(ci), "deleted_at": None}),
    )
    try:
        await session.flush()
        restored, skipped = await restore_links(session, context, user.username, is_id)
        await session.refresh(ci)
        result = CIRestoreOut(
            ci=await _ci_output(session, ci),
            restored_relation_ids=restored,
            skipped_relations=skipped,
        )
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _ci_integrity_error(exc) from exc
    except HTTPException:
        await session.rollback()
        raise
    return result


async def _get_system(session: AsyncSession, is_id: uuid.UUID, *, lock: bool = False) -> CI:
    system = await _get_alive(session, is_id, lock=lock)
    if system.type.code != "information_system":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "ИС не найдена")
    return system


@router.get("/{is_id}/editors", response_model=list[ISEditorOut])
async def list_is_editors(
    is_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.VIEWER))],
):
    await _get_system(session, is_id)
    return (
        await session.scalars(
            select(ISEditor).where(ISEditor.is_id == is_id).order_by(ISEditor.username)
        )
    ).all()


@router.post("/{is_id}/editors", response_model=ISEditorOut, status_code=201)
async def add_is_editor(
    is_id: uuid.UUID,
    data: ISEditorIn,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.ADMIN))],
):
    # FR-22: блокировка ИС сериализует изменение перечня с удалением ИС.
    await _get_system(session, is_id, lock=True)
    if await session.get(ISEditor, (is_id, data.username)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "УЗ уже в перечне ИС")
    editor = ISEditor(is_id=is_id, username=data.username, created_by=user.username)
    session.add(editor)
    await session.flush()
    audit.record(
        session,
        entity="is_editor",
        entity_id=is_id,
        action="create",
        actor=user.username,
        changes=audit.diff({}, {"username": data.username}),
    )
    await session.commit()
    return editor


@router.delete("/{is_id}/editors/{username}", status_code=204)
async def delete_is_editor(
    is_id: uuid.UUID,
    username: str,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.ADMIN))],
):
    await _get_system(session, is_id, lock=True)
    editor = await session.get(ISEditor, (is_id, username))
    if editor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    await session.delete(editor)
    audit.record(
        session,
        entity="is_editor",
        entity_id=is_id,
        action="delete",
        actor=user.username,
        changes=audit.diff({"username": username}, {}),
    )
    await session.commit()


@router.get("/{ci_id}/graph", response_model=Graph)
async def ci_graph(
    ci_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.VIEWER))],
    depth: Annotated[int, Query(ge=1, le=5)] = 2,
    direction: Direction = "both",
):
    await _get_alive(session, ci_id)
    return await graph.neighbourhood(session, ci_id, depth=depth, direction=direction)


@router.get("/{ci_id}/impact", response_model=Graph)
async def ci_impact(
    ci_id: uuid.UUID,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.VIEWER))],
    depth: Annotated[int, Query(ge=1, le=10)] = 10,
):
    """FR-10: всё, что транзитивно зависит от CI."""
    # TODO: вернуть путь до каждого затронутого CI
    await _get_alive(session, ci_id)
    return await graph.neighbourhood(
        session, ci_id, depth=depth, direction="upstream", impact_only=True
    )
