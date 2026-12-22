from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.security import Role, User, require

router = APIRouter(tags=["access"])


class CurrentUserOut(BaseModel):
    username: str
    role: Literal["viewer", "editor", "admin"]


@router.get("/me", response_model=CurrentUserOut)
async def current_user_info(user: Annotated[User, Depends(require(Role.VIEWER))]) -> CurrentUserOut:
    """FR-18: возвращает эффективную роль из проверенного API токена."""
    role: Literal["viewer", "editor", "admin"] = "viewer"
    if user.has(Role.ADMIN):
        role = "admin"
    elif user.has(Role.EDITOR):
        role = "editor"
    return CurrentUserOut(username=user.username, role=role)
