"""E2.8: CRUD CI, ключ ITSM и конкурентное редактирование (FR-1, FR-29, NFR-9)."""

import asyncio
import uuid
from datetime import datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.db import get_session
from app.core.security import Role, User, current_user
from app.main import create_app
from app.models import CI, AuditEvent, CIType, Relation
from app.models.relation import MEMBER_OF_ID


@pytest.fixture
async def inventory(api_client):
    types = {item["code"]: item["id"] for item in (await api_client.get("/api/v1/ci-types")).json()}
    systems = (
        await api_client.get("/api/v1/cis", params={"type_id": types["information_system"]})
    ).json()
    return types, systems["items"][0]["id"]


async def create_ci(api_client, inventory, name, *, code="server", **fields):
    types, is_id = inventory
    return await api_client.post(
        "/api/v1/cis",
        json={
            "type_id": types[code],
            "is_id": is_id,
            "name": name,
            **fields,
        },
    )


async def test_timestamp_conflict_and_retry(api_client, api_user, inventory, db):
    response = await create_ci(api_client, inventory, "concurrent", itsm_key="ITSM-101")
    assert response.status_code == 201, response.text
    original = response.json()
    ci_id = original["id"]
    url = f"/api/v1/cis/{ci_id}"
    assert original["is_id"] == inventory[1]
    assert (await api_client.patch(url, json={"description": "no timestamp"})).status_code == 422
    assert (
        await api_client.patch(
            url, json={"description": "naive", "updated_at": "2026-01-01T00:00:00"}
        )
    ).status_code == 422
    api_user.username = "first"
    response = await api_client.patch(
        url, json={"description": "first change", "updated_at": original["updated_at"]}
    )
    assert response.status_code == 200, response.text
    first = response.json()
    assert datetime.fromisoformat(first["updated_at"]) > datetime.fromisoformat(
        original["updated_at"]
    )
    api_user.username = "second"
    stale = {"description": "second change", "updated_at": original["updated_at"]}
    response = await api_client.patch(url, json=stale)
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == {
        "code": "ci_conflict",
        "message": "Запись изменена другим пользователем",
        "current": first,
    }
    assert (await api_client.get(url)).json() == first
    api_user.username = "third"
    response = await api_client.patch(
        url, json={"owner": "third", "updated_at": first["updated_at"]}
    )
    assert response.status_code == 200, response.text
    third = response.json()
    api_user.username = "second"
    response = await api_client.patch(url, json={**stale, "updated_at": first["updated_at"]})
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["current"] == third
    response = await api_client.patch(url, json={**stale, "updated_at": third["updated_at"]})
    assert response.status_code == 200, response.text
    final = response.json()
    assert final["owner"] == "third"
    assert final["description"] == "second change"
    assert final["itsm_key"] == "ITSM-101" and final["is_id"] == inventory[1]
    assert datetime.fromisoformat(final["updated_at"]) > datetime.fromisoformat(third["updated_at"])
    response = await api_client.patch(
        url, json={"description": final["description"], "updated_at": final["updated_at"]}
    )
    assert response.status_code == 200 and response.json() == final
    events = (
        await db.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.entity == "ci",
                AuditEvent.entity_id == ci_id,
                AuditEvent.action == "update",
            )
            .order_by(AuditEvent.id)
        )
    ).all()
    assert [event.actor for event in events] == ["first", "third", "second"]


async def test_itsm_key_unique_and_searchable(api_client, inventory, db):
    response = await create_ci(api_client, inventory, "first", itsm_key="ITSM-42")
    assert response.status_code == 201, response.text
    first = response.json()
    response = await create_ci(
        api_client,
        inventory,
        "second",
        code="vm",
        attributes={"ip": "192.0.2.2"},
        itsm_key="ITSM-42",
    )
    assert response.status_code == 409 and "itsm_key" in response.json()["detail"], response.text
    response = await create_ci(api_client, inventory, "second", itsm_key=None)
    assert response.status_code == 201, response.text
    second = response.json()
    url = f"/api/v1/cis/{second['id']}"
    response = await api_client.patch(
        url, json={"itsm_key": "ITSM-42", "updated_at": second["updated_at"]}
    )
    assert response.status_code == 409 and "itsm_key" in response.json()["detail"], response.text
    rows = (await api_client.get("/api/v1/cis", params={"itsm_key": "ITSM-42"})).json()
    assert rows["total"] == 1 and rows["items"][0] == first
    assert (await api_client.get("/api/v1/cis", params={"itsm_key": "ITSM-4"})).json()["total"] == 0
    assert (await api_client.delete(f"/api/v1/cis/{first['id']}")).status_code == 204
    response = await api_client.patch(
        url, json={"itsm_key": "ITSM-42", "updated_at": second["updated_at"]}
    )
    assert response.status_code == 200, response.text
    changed = response.json()
    assert changed["itsm_key"] == "ITSM-42"
    response = await api_client.patch(
        url, json={"itsm_key": None, "updated_at": changed["updated_at"]}
    )
    assert response.status_code == 200 and response.json()["itsm_key"] is None
    events = (
        await db.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.entity == "ci",
                AuditEvent.entity_id == second["id"],
                AuditEvent.action == "update",
            )
            .order_by(AuditEvent.id)
        )
    ).all()
    assert [event.changes["itsm_key"] for event in events] == [
        {"old": None, "new": "ITSM-42"},
        {"old": "ITSM-42", "new": None},
    ]


async def test_edit_of_deleted_ci_is_blocked(api_client, inventory):
    response = await create_ci(api_client, inventory, "deleted-ci")
    assert response.status_code == 201, response.text
    record = response.json()
    url = f"/api/v1/cis/{record['id']}"
    assert (await api_client.delete(url)).status_code == 204
    response = await api_client.patch(
        url, json={"description": "late edit", "updated_at": record["updated_at"]}
    )
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == {"code": "ci_deleted", "message": "CI удалён"}
    assert (await api_client.get(url)).status_code == 404


async def test_vm_dns_name_is_normalized_and_unique(api_client, inventory):
    attrs = {"ip": "192.0.2.1"}
    response = await create_ci(api_client, inventory, "Node.EXAMPLE.", code="vm", attributes=attrs)
    assert response.status_code == 201, response.text
    record = response.json()
    assert record["name"] == "node.example"
    response = await create_ci(api_client, inventory, "NODE.example", code="vm", attributes=attrs)
    assert response.status_code == 409 and "name" in response.json()["detail"], response.text
    response = await create_ci(api_client, inventory, "bad name", code="vm", attributes=attrs)
    assert response.status_code == 422, response.text
    response = await api_client.patch(
        f"/api/v1/cis/{record['id']}",
        json={"name": "NEW.Example.", "updated_at": record["updated_at"]},
    )
    assert response.status_code == 200 and response.json()["name"] == "new.example"


async def test_json_type_change_is_saved_and_advances_timestamp(api_client, inventory):
    response = await create_ci(api_client, inventory, "json-change", attributes={"custom": True})
    assert response.status_code == 201, response.text
    record = response.json()
    url = f"/api/v1/cis/{record['id']}"
    response = await api_client.patch(
        url, json={"attributes": {"custom": 1}, "updated_at": record["updated_at"]}
    )
    assert response.status_code == 200, response.text
    changed = response.json()
    assert type(changed["attributes"]["custom"]) is int
    assert changed["updated_at"] != record["updated_at"]
    saved = (await api_client.get(url)).json()
    assert type(saved["attributes"]["custom"]) is int


async def test_parallel_requests_only_one_writes(database_url):
    # Отдельные подключения нужны для проверки блокировки, а не savepoint одной сессии.
    engine = create_async_engine(database_url)
    ci_id = uuid.uuid4()
    membership_id = uuid.uuid4()
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            type_id = await session.scalar(select(CIType.id).where(CIType.code == "server"))
            is_id = await session.scalar(
                select(CI.id)
                .join(CIType, CIType.id == CI.type_id)
                .where(
                    CIType.code == "information_system",
                    CI.deleted_at.is_(None),
                    CI.attributes["code"].astext == "INFRA",
                )
            )
            ci = CI(
                id=ci_id,
                type_id=type_id,
                name=f"parallel-{ci_id}",
                created_by="test",
                updated_by="test",
            )
            session.add(ci)
            await session.flush()
            session.add(
                Relation(
                    id=membership_id,
                    type_id=MEMBER_OF_ID,
                    source_id=ci_id,
                    target_id=is_id,
                    created_by="test",
                    updated_by="test",
                )
            )
            await session.commit()
        app = create_app()

        async def session_override():
            async with AsyncSession(engine, expire_on_commit=False) as session:
                yield session

        async def user_override():
            return User("parallel", {Role.ADMIN})

        app.dependency_overrides[get_session] = session_override
        app.dependency_overrides[current_user] = user_override
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            url = f"/api/v1/cis/{ci_id}"
            record = (await client.get(url)).json()
            responses = await asyncio.wait_for(
                asyncio.gather(
                    *[
                        client.patch(
                            url,
                            json={"description": description, "updated_at": record["updated_at"]},
                        )
                        for description in ("first", "second")
                    ]
                ),
                timeout=10,
            )
            assert sorted(response.status_code for response in responses) == [200, 409]
            winner = next(response.json() for response in responses if response.status_code == 200)
            conflict = next(
                response.json()["detail"] for response in responses if response.status_code == 409
            )
            assert conflict["current"] == winner
            assert (await client.get(url)).json() == winner
    finally:
        # Убираем только созданные этим тестом данные из тестовой БД.
        async with engine.begin() as connection:
            await connection.execute(
                delete(AuditEvent).where(
                    AuditEvent.entity == "ci", AuditEvent.entity_id == str(ci_id)
                )
            )
            await connection.execute(delete(Relation).where(Relation.id == membership_id))
            await connection.execute(delete(CI).where(CI.id == ci_id))
        await engine.dispose()
