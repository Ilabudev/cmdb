"""NFR-1/2: нагрузочный сценарий F-01 на отдельной тестовой PostgreSQL.

Запуск: bash scripts/test_backend.sh tests/benchmark_information_systems.py -s -q
"""

import asyncio
import math
from time import perf_counter

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.db import get_session
from app.core.security import Role, User, current_user
from app.main import create_app

SYSTEMS = 1000
MEMBERS = 19_000
USERS = 20
REQUESTS_PER_USER = 5
ACTOR = "f01-load-test"


async def populate(engine):
    async with engine.begin() as conn:
        # Нагрузочная выборка создаётся только в отдельной тестовой БД.
        await conn.execute(
            text("""
                INSERT INTO cis (id, type_id, name, status, attributes, created_by, updated_by)
                SELECT md5('f01-system-' || n)::uuid, t.id, 'Load system ' || n, 'active',
                    jsonb_build_object(
                        'code', 'LOAD-' || n, 'kind',
                        CASE WHEN n % 2 = 0 THEN 'business' ELSE 'infrastructure' END,
                        'criticality', 'business_critical'),
                    CAST(:actor AS varchar), CAST(:actor AS varchar)
                FROM generate_series(1, CAST(:systems AS integer)) AS n
                CROSS JOIN ci_types t WHERE t.code = 'information_system'
                """),
            {"systems": SYSTEMS, "actor": ACTOR},
        )
        await conn.execute(
            text("""
                INSERT INTO cis (id, type_id, name, status, attributes, created_by, updated_by)
                SELECT md5('f01-member-' || n)::uuid, t.id, 'Load member ' || n, 'active',
                    '{}'::jsonb,
                    CAST(:actor AS varchar), CAST(:actor AS varchar)
                FROM generate_series(1, CAST(:members AS integer)) AS n
                CROSS JOIN ci_types t WHERE t.code = 'server'
                """),
            {"members": MEMBERS, "actor": ACTOR},
        )
        await conn.execute(
            text("""
                INSERT INTO relations (id, type_id, source_id, target_id, created_by, updated_by)
                SELECT gen_random_uuid(), -1, md5('f01-member-' || n)::uuid,
                    md5('f01-system-' || ((n - 1) % CAST(:systems AS integer) + 1))::uuid,
                    CAST(:actor AS varchar), CAST(:actor AS varchar)
                FROM generate_series(1, CAST(:members AS integer)) AS n
                """),
            {"systems": SYSTEMS, "members": MEMBERS, "actor": ACTOR},
        )
        await conn.execute(
            text("""
                INSERT INTO relations (id, type_id, source_id, target_id, created_by, updated_by)
                SELECT gen_random_uuid(), t.id, md5('f01-member-' || n)::uuid,
                    md5('f01-member-' || ((n + step - 1) % CAST(:members AS integer) + 1))::uuid,
                    CAST(:actor AS varchar), CAST(:actor AS varchar)
                FROM generate_series(1, CAST(:members AS integer)) n
                CROSS JOIN generate_series(1, 4) step
                CROSS JOIN relation_types t WHERE t.code = 'depends_on'
                """),
            {"members": MEMBERS, "actor": ACTOR},
        )
        await conn.execute(text("ANALYZE cis"))
        await conn.execute(text("ANALYZE relations"))


@pytest.mark.parametrize("registry", ["information-systems", "cis"])
async def test_registry_p95_at_target_volume(database_url, registry):
    engine = create_async_engine(database_url, pool_size=USERS, max_overflow=0)
    try:
        await populate(engine)
        app = create_app()

        async def session_override():
            async with AsyncSession(engine) as session:
                yield session

        app.dependency_overrides[get_session] = session_override
        app.dependency_overrides[current_user] = lambda: User(ACTOR, {Role.ADMIN})

        async with engine.connect() as conn:
            sizes = (
                await conn.execute(
                    text("SELECT (SELECT count(*) FROM cis), (SELECT count(*) FROM relations)")
                )
            ).one()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:

            async def request(index):
                started = perf_counter()
                if registry == "information-systems":
                    params = {
                        "q": "LOAD",
                        "kind": "business" if index % 2 == 0 else "infrastructure",
                        "criticality": "business_critical",
                        "status": "active",
                        "sort_by": "ci_count" if index % 2 == 0 else "name",
                        "sort_direction": "desc",
                        "limit": 50,
                    }
                else:
                    params = {
                        "q": "Load member",
                        "status": "active",
                        "sort_by": "type" if index % 2 == 0 else "name",
                        "sort_direction": "desc",
                        "limit": 50,
                    }
                response = await client.get(f"/api/v1/{registry}", params=params)
                elapsed = (perf_counter() - started) * 1000
                assert response.status_code == 200, response.text
                payload = response.json()
                assert len(payload["items"]) == 50
                if registry == "information-systems":
                    assert payload["total"] == SYSTEMS // 2
                    assert all(item["ci_count"] == MEMBERS // SYSTEMS for item in payload["items"])
                else:
                    assert payload["total"] == MEMBERS
                    assert all(item["is_id"] for item in payload["items"])
                return elapsed

            # Заполняем пул соединений и прогреваем SQL перед измерением.
            await asyncio.gather(*(request(i) for i in range(USERS)))

            async def user_workload(index):
                return [await request(index + i) for i in range(REQUESTS_PER_USER)]

            batches = await asyncio.gather(*(user_workload(i) for i in range(USERS)))
        measurements = sorted(value for batch in batches for value in batch)
        p95 = measurements[math.ceil(len(measurements) * 0.95) - 1]
        print(
            f"NFR-1/2 {registry}: {sizes[0]} CI, {sizes[1]} relations, {USERS} concurrent users, "
            f"{len(measurements)} requests; p95={p95:.1f} ms"
        )
        assert p95 < 500
    finally:
        async with engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM relations WHERE created_by = CAST(:actor AS varchar)"),
                {"actor": ACTOR},
            )
            await conn.execute(
                text("DELETE FROM cis WHERE created_by = CAST(:actor AS varchar)"), {"actor": ACTOR}
            )
        await engine.dispose()
