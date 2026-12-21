from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.security import Role, User, require
from app.schemas import AuditEventOut
from app.services import audit

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=list[AuditEventOut])
async def list_events(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require(Role.VIEWER))],
    entity: str | None = None,
    entity_id: str | None = None,
    actor: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return await audit.list_events(
        session,
        entity=entity,
        entity_id=entity_id,
        actor=actor,
        since=since,
        until=until,
        limit=limit,
        offset=offset,
    )
