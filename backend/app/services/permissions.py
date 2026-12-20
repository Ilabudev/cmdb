"""FR-19: общая проверка права на запись в ИС."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import Role, User
from app.models import CI, CIType, ISEditor, Relation
from app.models.relation import MEMBER_OF_ID


async def require_is_editor(session: AsyncSession, user: User, is_id: uuid.UUID) -> None:
    if user.has(Role.ADMIN):
        return
    if user.has(Role.EDITOR):
        # Изменение перечня УЗ и запись CI должны выполняться последовательно.
        system_id = await session.scalar(
            select(CI.id)
            .join(CIType, CIType.id == CI.type_id)
            .where(CI.id == is_id, CI.deleted_at.is_(None), CIType.code == "information_system")
            .with_for_update(of=CI)
        )
        if system_id is not None:
            editor = await session.get(ISEditor, (is_id, user.username))
            if editor is not None:
                return
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Нет права на изменение CI в этой ИС")


async def require_ci_editor(session: AsyncSession, user: User, ci: CI) -> None:
    if user.has(Role.ADMIN):
        return
    if ci.type.code != "information_system" and user.has(Role.EDITOR):
        is_id = await session.scalar(
            select(Relation.target_id)
            .join(CI, CI.id == Relation.target_id)
            .join(CIType, CIType.id == CI.type_id)
            .where(
                Relation.source_id == ci.id,
                Relation.type_id == MEMBER_OF_ID,
                Relation.deleted_at.is_(None),
                CI.deleted_at.is_(None),
                CIType.code == "information_system",
            )
        )
        if is_id is not None:
            await require_is_editor(session, user, is_id)
            return
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Нет права на изменение CI")
