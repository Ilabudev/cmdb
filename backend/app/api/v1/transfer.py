"""Импорт/экспорт CSV и XLSX (FR-12 … FR-15). Пока только контракт эндпоинтов."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from app.core.security import Role, User, require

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
    type_id: int,
    _: Annotated[User, Depends(require(Role.VIEWER))],
    format: Literal["csv", "xlsx"] = "xlsx",
):
    raise _NOT_YET


@router.get("/import/template/{type_id}")
async def import_template(
    type_id: int,
    _: Annotated[User, Depends(require(Role.VIEWER))],
    format: Literal["csv", "xlsx"] = "xlsx",
):
    raise _NOT_YET
