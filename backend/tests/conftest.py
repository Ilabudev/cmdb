"""NFR-8: общие фикстуры интеграционных тестов на PostgreSQL."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.db import get_session
from app.core.security import Role, User, current_user
from app.main import create_app


@pytest.fixture(scope="session")
def database_url():
    url = os.getenv("CMDB_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Для интеграционных тестов запустите scripts/test_backend.sh")
    backend = Path(__file__).resolve().parents[1]
    env = {**os.environ, "CMDB_DATABASE_URL": url}
    for args in (("-m", "alembic", "upgrade", "head"), ("-m", "app.seed")):
        subprocess.run([sys.executable, *args], cwd=backend, env=env, check=True)
    return url


@pytest.fixture
async def db(database_url):
    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as conn:
            transaction = await conn.begin()
            try:
                async with AsyncSession(
                    bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
                ) as session:
                    yield session
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


@pytest.fixture
def api_user():
    return User("test", {Role.ADMIN})


@pytest.fixture
async def api_client(db, api_user):
    app = create_app()

    async def session_override():
        yield db

    async def user_override():
        return api_user

    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[current_user] = user_override
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
