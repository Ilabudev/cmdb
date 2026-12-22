"""Импорт/экспорт CSV и XLSX (FR-12 … FR-15)."""

import csv
import io
import json
import uuid
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.cis import _ci_outputs, ci_selection
from app.core.db import get_session
from app.core.security import Role, User, require
from app.models import CIStatus
from app.schemas import CISearchMode, CISortField, SortDirection

router = APIRouter(tags=["import-export"])

_NOT_YET = HTTPException(status.HTTP_501_NOT_IMPLEMENTED, "Not implemented yet")


@router.post("/import/cis")
async def import_cis(
    type_id: Annotated[int, Form()],
    file: Annotated[UploadFile, File()],
    _: Annotated[User, Depends(require(Role.EDITOR))],
    mode: Annotated[Literal["create", "upsert"], Form()] = "upsert",
    dry_run: Annotated[bool, Form()] = True,
):
    """Колонки файла: name, status, owner, description, tags, <атрибуты типа>.

    dry_run=true возвращает отчёт без изменений; false — применяет атомарно.
    """
    raise _NOT_YET


@router.post("/import/relations")
async def import_relations(
    file: Annotated[UploadFile, File()],
    _: Annotated[User, Depends(require(Role.EDITOR))],
    dry_run: Annotated[bool, Form()] = True,
):
    """Колонки: source_type, source_name, relation_type, target_type, target_name."""
    raise _NOT_YET


@router.get("/export/cis")
async def export_cis(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.VIEWER))],
    format: Literal["csv", "xlsx"] = "xlsx",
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
    attribute_filters: str | None = None,
    sort_by: CISortField = "name",
    sort_direction: SortDirection = "asc",
    deleted: bool = False,
):
    """FR-15: экспорт всей текущей выборки реестра CI."""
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
    items = (await session.scalars(stmt)).all()
    outputs = await _ci_outputs(session, items, deleted=deleted)
    fields = [
        "id",
        "type_id",
        "is_id",
        "name",
        "status",
        "itsm_key",
        "owner",
        "description",
        "tags",
        "attributes",
        "created_at",
        "created_by",
        "updated_at",
        "updated_by",
    ]

    def row(ci):
        data = ci.model_dump(mode="json")
        return [
            json.dumps(data[field], ensure_ascii=False)
            if isinstance(data[field], (list, dict))
            else data[field]
            for field in fields
        ]

    if format == "csv":
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(fields)
        for ci in outputs:
            # Табличный редактор не должен интерпретировать пользовательский текст как формулу.
            writer.writerow(
                [
                    "'" + value
                    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@"))
                    else value
                    for value in row(ci)
                ]
            )
        content = stream.getvalue().encode("utf-8-sig")
        media_type = "text/csv"
    else:
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet("CI")
        sheet.append(fields)
        for ci in outputs:
            cells = []
            for value in row(ci):
                cell = WriteOnlyCell(sheet, value=value)
                if isinstance(value, str):
                    cell.data_type = "s"
                cells.append(cell)
            sheet.append(cells)
        buffer = io.BytesIO()
        workbook.save(buffer)
        content = buffer.getvalue()
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="cis.{format}"'},
    )


@router.get("/import/template/{type_id}")
async def import_template(
    type_id: int,
    _: Annotated[User, Depends(require(Role.VIEWER))],
    format: Literal["csv", "xlsx"] = "xlsx",
):
    raise _NOT_YET
