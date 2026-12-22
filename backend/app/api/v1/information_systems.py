"""FR-2, FR-19–22: реестр ИС и отбор полномочий на изменение состава."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, false, func, literal_column, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.security import Role, User, require
from app.models import CI, CIStatus, CIType, ISEditor, Relation
from app.models.relation import MEMBER_OF_ID
from app.schemas import (
    InformationSystemOut,
    InformationSystemPage,
    ISCriticality,
    ISKind,
    ISSortField,
    SortDirection,
)

router = APIRouter(prefix="/information-systems", tags=["information-systems"])


@router.get("", response_model=InformationSystemPage)
async def list_information_systems(
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[User, Depends(require(Role.VIEWER))],
    q: str | None = None,
    kind: Annotated[list[ISKind] | None, Query()] = None,
    criticality: Annotated[list[ISCriticality] | None, Query()] = None,
    status_: Annotated[list[CIStatus] | None, Query(alias="status")] = None,
    editable_only: bool = False,
    sort_by: ISSortField = "name",
    sort_direction: SortDirection = "asc",
    limit: Annotated[int, Query(description="Размер страницы: 25, 50 или 100")] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> InformationSystemPage:
    if limit not in {25, 50, 100}:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, {"limit": "Допустимы 25, 50 или 100"}
        )

    system_type = select(CIType.id).where(CIType.code == "information_system").scalar_subquery()
    live_systems = (
        select(
            CI.id,
            CI.attributes["code"].astext.label("code"),
            CI.name,
            CI.attributes["kind"].astext.label("kind"),
            CI.attributes["criticality"].astext.label("criticality"),
            CI.status,
        )
        .where(CI.type_id == system_type, CI.deleted_at.is_(None))
        .cte("live_systems")
    )
    columns = live_systems.c
    filtered = select(live_systems)
    if q and q.strip():
        # FR-2: символы шаблонов LIKE входят в буквальную подстроку поиска.
        escaped = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        filtered = filtered.where(
            or_(columns.name.ilike(pattern, escape="\\"), columns.code.ilike(pattern, escape="\\"))
        )
    if kind:
        filtered = filtered.where(columns.kind.in_(kind))
    if criticality:
        filtered = filtered.where(columns.criticality.in_(criticality))
    if status_:
        filtered = filtered.where(columns.status.in_(status_))
    if editable_only and not user.has(Role.ADMIN):
        # FR-19, FR-22: наличие УЗ в перечне само по себе недостаточно без роли editor.
        if user.has(Role.EDITOR):
            editable_ids = select(ISEditor.is_id).where(ISEditor.username == user.username)
            filtered = filtered.where(columns.id.in_(editable_ids))
        else:
            filtered = filtered.where(false())

    matched = filtered.cte("matched_systems")

    def order_by(source):
        field = source.c[sort_by]
        if sort_by in {"code", "name"}:
            field = func.lower(field)
        return field.desc() if sort_direction == "desc" else field.asc(), source.c.id

    # При сортировке по атрибутам подсчитываем участников только для текущей страницы.
    # Сортировка по числу CI требует агрегирования всей отфильтрованной выборки.
    candidates = matched
    if sort_by != "ci_count":
        candidates = select(matched).order_by(*order_by(matched)).limit(limit).offset(offset).cte()

    # Группируем живых участников вместе с кандидатами, сохраняя пустые ИС.
    # Константа системного типа позволяет использовать частичный индекс PostgreSQL.
    counted = (
        select(candidates, func.count(CI.id).label("ci_count"))
        .select_from(candidates)
        .outerjoin(
            Relation,
            and_(
                Relation.target_id == candidates.c.id,
                Relation.type_id == literal_column(str(MEMBER_OF_ID)),
                Relation.deleted_at.is_(None),
            ),
        )
        .outerjoin(
            CI,
            and_(
                CI.id == Relation.source_id,
                CI.deleted_at.is_(None),
                CI.type_id != system_type,
            ),
        )
        .group_by(*candidates.c)
        .cte("counted_systems")
    )
    page = select(counted).order_by(*order_by(counted))
    if sort_by == "ci_count":
        page = page.limit(limit).offset(offset)
    page = page.subquery("system_page")

    # Единый снимок данных для итогов и страницы, включая пустые страницы.
    totals = select(
        select(func.count()).select_from(matched).scalar_subquery().label("total"),
        select(func.count()).select_from(live_systems).scalar_subquery().label("registry_total"),
    ).subquery("registry_counts")
    query = (
        select(page, totals).select_from(totals.outerjoin(page, true())).order_by(*order_by(page))
    )
    rows = (await session.execute(query)).mappings().all()
    return InformationSystemPage(
        items=[InformationSystemOut.model_validate(row) for row in rows if row["id"] is not None],
        total=rows[0]["total"],
        registry_total=rows[0]["registry_total"],
        limit=limit,
        offset=offset,
    )
