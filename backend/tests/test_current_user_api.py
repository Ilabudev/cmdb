"""FR-18: эффективная роль для интерфейса определяется сервером."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.security import Role, User, current_user
from app.main import create_app


@pytest.mark.parametrize(
    ("roles", "expected"),
    [
        ({Role.VIEWER}, "viewer"),
        ({Role.EDITOR}, "editor"),
        ({Role.ADMIN, Role.VIEWER}, "admin"),
        (set(), None),
    ],
)
async def test_current_user(roles, expected):
    app = create_app()

    async def user_override():
        return User("operator", roles)

    app.dependency_overrides[current_user] = user_override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/v1/me")
    if expected is None:
        assert response.status_code == 403
    else:
        assert response.status_code == 200
        assert response.json() == {"username": "operator", "role": expected}
