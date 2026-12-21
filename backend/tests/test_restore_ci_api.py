"""E2.9: восстановление CI и связей (FR-4, FR-19, FR-21, FR-32)."""

import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.db import get_session
from app.core.security import Role, User, current_user
from app.main import create_app
from app.models import CI, AuditEvent, Relation


@pytest.fixture
async def inventory(api_client):
    types = {item["code"]: item["id"] for item in (await api_client.get("/api/v1/ci-types")).json()}
    relation_types = {
        item["code"]: item["id"] for item in (await api_client.get("/api/v1/relation-types")).json()
    }
    systems = (
        await api_client.get("/api/v1/cis", params={"type_id": types["information_system"]})
    ).json()
    return types, relation_types, systems["items"][0]["id"]


async def create_ci(client, type_id, is_id, name, **fields):
    response = await client.post(
        "/api/v1/cis", json={"type_id": type_id, "is_id": is_id, "name": name, **fields}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def create_system(client, type_id, code):
    return await create_ci(
        client,
        type_id,
        None,
        code,
        attributes={"code": code, "kind": "business", "criticality": "office"},
    )


async def create_relation(client, type_id, source_id, target_id, **fields):
    response = await client.post(
        "/api/v1/relations",
        json={"type_id": type_id, "source_id": source_id, "target_id": target_id, **fields},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def delete_ci(client, ci_id):
    response = await client.delete(f"/api/v1/cis/{ci_id}")
    assert response.status_code == 204, response.text
    response = await client.get(f"/api/v1/cis/{ci_id}/deleted")
    assert response.status_code == 200, response.text
    return response.json()


async def restore_ci(client, deleted, **patch):
    return await client.post(
        f"/api/v1/cis/{deleted['id']}/restore", json={"updated_at": deleted["updated_at"], **patch}
    )


async def live_links(client, ci_id):
    return {
        item["id"]
        for item in (await client.get("/api/v1/relations", params={"ci_id": ci_id})).json()
    }


async def restore_events(db, entity, entity_id):
    return (
        await db.scalars(
            select(AuditEvent).where(
                AuditEvent.entity == entity,
                AuditEvent.entity_id == entity_id,
                AuditEvent.action == "restore",
            )
        )
    ).all()


async def test_restore_manual_incoming_link_with_own_ci_permissions(
    api_client, api_user, inventory, db
):
    types, rtypes, _ = inventory
    own = await create_system(api_client, types["information_system"], "OWN")
    other = await create_system(api_client, types["information_system"], "OTHER")
    assert (
        await api_client.post(f"/api/v1/cis/{own}/editors", json={"username": "operator"})
    ).status_code == 201
    source = await create_ci(api_client, types["server"], other, "foreign-source")
    target = await create_ci(api_client, types["server"], own, "own-target")
    incoming = await create_relation(api_client, rtypes["depends_on"], source, target)
    outgoing = await create_relation(api_client, rtypes["depends_on"], target, source)
    assert (await api_client.delete(f"/api/v1/relations/{incoming}")).status_code == 204
    api_user.username = "operator"
    api_user.roles = {Role.EDITOR}
    deleted = await delete_ci(api_client, target)
    assert deleted["is_id"] == own and deleted["deleted_at"]
    api_user.username = "outsider"
    assert (await restore_ci(api_client, deleted)).status_code == 403
    api_user.username = "operator"
    stale = await restore_ci(api_client, deleted, updated_at="2024-01-01T00:00:00Z")
    assert stale.status_code == 409 and stale.json()["detail"]["current"] == deleted
    response = await restore_ci(api_client, deleted, description="restored")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["ci"]["is_id"] == own and result["ci"]["description"] == "restored"
    assert {incoming, outgoing} <= set(result["restored_relation_ids"])
    assert not result["skipped_relations"]
    assert {incoming, outgoing} <= await live_links(api_client, target)
    assert (await api_client.delete(f"/api/v1/relations/{incoming}")).status_code == 403
    for relation_id in (incoming, outgoing):
        events = await restore_events(db, "relation", relation_id)
        assert len(events) == 1 and events[0].actor == "operator"
    events = await restore_events(db, "ci", target)
    assert len(events) == 1
    assert events[0].changes["description"]["new"] == "restored"
    assert events[0].changes["deleted_at"]["new"] is None
    assert (await restore_ci(api_client, deleted)).status_code == 409


async def test_restore_second_endpoint_retries_skipped_link(api_client, inventory, db):
    types, rtypes, is_id = inventory
    first = await create_ci(api_client, types["server"], is_id, "first")
    second = await create_ci(api_client, types["server"], is_id, "second")
    relation = await create_relation(api_client, rtypes["depends_on"], first, second)
    first_deleted = await delete_ci(api_client, first)
    second_deleted = await delete_ci(api_client, second)
    response = await restore_ci(api_client, first_deleted)
    assert response.status_code == 200, response.text
    skipped = next(
        item for item in response.json()["skipped_relations"] if item["relation_id"] == relation
    )
    assert skipped["reason"] == "endpoint_deleted" and skipped["related_ci_id"] == second
    assert relation not in await live_links(api_client, first)
    response = await restore_ci(api_client, second_deleted)
    assert response.status_code == 200, response.text
    assert relation in response.json()["restored_relation_ids"]
    assert relation in await live_links(api_client, first)
    assert len(await restore_events(db, "relation", relation)) == 1


async def test_newer_duplicate_wins_and_distinct_keys_restore(api_client, inventory, db):
    types, _, is_id = inventory
    first = await create_ci(api_client, types["server"], is_id, "key-first")
    second = await create_ci(api_client, types["server"], is_id, "key-second")
    response = await api_client.post(
        "/api/v1/relation-types",
        json={
            "code": "keyed",
            "name": "Keyed",
            "reverse_name": "Reverse",
            "attribute_schema": {"properties": {"channel": {"type": "string"}}},
            "key_attributes": ["channel"],
        },
    )
    assert response.status_code == 201, response.text
    type_id = response.json()["id"]
    old = await create_relation(
        api_client, type_id, first, second, attributes={"channel": "one"}, description="old"
    )
    assert (await api_client.delete(f"/api/v1/relations/{old}")).status_code == 204
    new = await create_relation(
        api_client, type_id, first, second, attributes={"channel": "one"}, description="new"
    )
    distinct = await create_relation(
        api_client, type_id, first, second, attributes={"channel": "two"}
    )
    response = await api_client.post(
        "/api/v1/relations",
        json={
            "type_id": type_id,
            "source_id": first,
            "target_id": second,
            "attributes": {"channel": "one"},
        },
    )
    assert response.status_code == 409, response.text
    # Фикстура использует одну внешнюю транзакцию. Задаём разное время создания явно.
    old_row = await db.get(Relation, uuid.UUID(old))
    new_row = await db.get(Relation, uuid.UUID(new))
    old_row.created_at = datetime(2024, 1, 1, tzinfo=UTC)
    new_row.created_at = datetime(2025, 1, 1, tzinfo=UTC)
    await db.commit()
    deleted = await delete_ci(api_client, second)
    response = await restore_ci(api_client, deleted)
    assert response.status_code == 200, response.text
    result = response.json()
    assert {new, distinct} <= set(result["restored_relation_ids"])
    skipped = next(item for item in result["skipped_relations"] if item["relation_id"] == old)
    assert skipped["reason"] == "duplicate" and skipped["duplicate_relation_id"] == new
    assert {new, distinct} <= await live_links(api_client, first)
    assert old not in await live_links(api_client, first)
    preview = await api_client.post(
        f"/api/v1/relation-types/{type_id}/preview", json={"key_attributes": []}
    )
    assert preview.status_code == 200 and not preview.json()["compatible"]
    assert {item["id"] for item in preview.json()["conflicts"]} == {new, distinct}
    assert (
        await api_client.patch(f"/api/v1/relation-types/{type_id}", json={"key_attributes": []})
    ).status_code == 409
    assert (await api_client.delete(f"/api/v1/relations/{distinct}")).status_code == 204
    proposal = {"key_attributes": [], "attribute_schema": {}}
    preview = (
        await api_client.post(f"/api/v1/relation-types/{type_id}/preview", json=proposal)
    ).json()
    assert preview["compatible"] and preview["affected_count"] == 1
    response = await api_client.patch(
        f"/api/v1/relation-types/{type_id}",
        json=proposal,
        params={
            "confirmation_token": preview["confirmation_token"],
            "confirm_removed_count": 1,
        },
    )
    assert response.status_code == 200, response.text
    current = (await api_client.get("/api/v1/relations", params={"ci_id": first})).json()
    assert next(item for item in current if item["id"] == new)["attributes"] == {}


async def test_invalid_deleted_links_are_skipped(api_client, inventory):
    types, rtypes, is_id = inventory
    first = await create_ci(api_client, types["server"], is_id, "invalid-first")
    second = await create_ci(api_client, types["server"], is_id, "invalid-second")
    pair_link = await create_relation(api_client, rtypes["depends_on"], first, second)
    schema_link = await create_relation(api_client, rtypes["runs_on"], first, second)
    deleted = await delete_ci(api_client, second)
    response = await api_client.patch(
        f"/api/v1/relation-types/{rtypes['depends_on']}",
        json={"allowed_pairs": [{"source": "vm", "target": "server"}]},
    )
    assert response.status_code == 200, response.text
    response = await api_client.patch(
        f"/api/v1/relation-types/{rtypes['runs_on']}",
        json={
            "attribute_schema": {"properties": {"slot": {"type": "integer"}}, "required": ["slot"]}
        },
    )
    assert response.status_code == 200, response.text
    response = await restore_ci(api_client, deleted)
    assert response.status_code == 200, response.text
    skipped = {item["relation_id"]: item for item in response.json()["skipped_relations"]}
    assert skipped[pair_link]["reason"] == "invalid_relation"
    assert (
        skipped[schema_link]["reason"] == "invalid_relation"
        and "slot" in skipped[schema_link]["fields"]
    )
    assert pair_link not in await live_links(api_client, first)
    assert schema_link not in await live_links(api_client, first)


async def test_network_pair_unique_and_invalid_rule_key_skipped(api_client, inventory):
    types, rtypes, is_id = inventory
    source = await create_ci(
        api_client, types["vm"], is_id, "network-restore-source", attributes={"ip": "192.0.2.5"}
    )
    target = await create_ci(
        api_client, types["vm"], is_id, "network-restore-target", attributes={"ip": "192.0.2.6"}
    )
    rules = [
        {"protocol": "tcp", "port": "80", "source": "manual", "description": "HTTP"},
        {"protocol": "tcp", "port": "443", "source": "manual", "description": "HTTPS"},
    ]
    relation = await create_relation(
        api_client, rtypes["network_flow"], source, target, attributes={"rules": rules}
    )
    response = await api_client.post(
        "/api/v1/relations",
        json={
            "type_id": rtypes["network_flow"],
            "source_id": source,
            "target_id": target,
            "attributes": {
                "rules": [{"protocol": "icmp", "source": "manual", "description": "ping"}]
            },
        },
    )
    assert response.status_code == 409, response.text
    deleted = await delete_ci(api_client, target)
    response = await api_client.patch(
        f"/api/v1/relation-types/{rtypes['network_flow']}", json={"key_attributes": ["protocol"]}
    )
    assert response.status_code == 200, response.text
    response = await restore_ci(api_client, deleted)
    assert response.status_code == 200, response.text
    skipped = next(
        item for item in response.json()["skipped_relations"] if item["relation_id"] == relation
    )
    assert skipped["reason"] == "invalid_relation" and "rules.1" in skipped["fields"]
    assert relation not in await live_links(api_client, source)


async def test_restore_repairs_schema_and_unique_fields_atomically(api_client, inventory, db):
    _, _, is_id = inventory
    response = await api_client.post(
        "/api/v1/ci-types",
        json={
            "code": "restorable",
            "name": "Restorable",
            "attribute_schema": {"properties": {"version": {"type": "string"}}},
        },
    )
    assert response.status_code == 201, response.text
    type_id = response.json()["id"]
    ci_id = await create_ci(api_client, type_id, is_id, "reusable", itsm_key="ITSM-restore")
    deleted = await delete_ci(api_client, ci_id)
    response = await api_client.patch(
        f"/api/v1/ci-types/{type_id}",
        json={
            "attribute_schema": {
                "properties": {"version": {"type": "string"}},
                "required": ["version"],
            }
        },
    )
    assert response.status_code == 200, response.text
    response = await restore_ci(api_client, deleted)
    assert response.status_code == 422 and "version" in response.json()["detail"]["attributes"], (
        response.text
    )
    other_id = await create_ci(
        api_client,
        type_id,
        is_id,
        "reusable",
        attributes={"version": "v2"},
        itsm_key="ITSM-restore",
    )
    response = await restore_ci(api_client, deleted, attributes={"version": "v1"}, itsm_key=None)
    assert response.status_code == 409 and "name" in response.json()["detail"], response.text
    response = await restore_ci(api_client, deleted, name="restored", attributes={"version": "v1"})
    assert response.status_code == 409 and "itsm_key" in response.json()["detail"], response.text
    assert (await api_client.get(f"/api/v1/cis/{ci_id}/deleted")).json() == deleted
    assert not await restore_events(db, "ci", ci_id)
    response = await restore_ci(
        api_client, deleted, name="restored", itsm_key=None, attributes={"version": "v1"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["ci"]["name"] == "restored" and response.json()["ci"]["attributes"] == {
        "version": "v1"
    }
    assert (await api_client.get(f"/api/v1/cis/{other_id}")).status_code == 200
    events = await restore_events(db, "ci", ci_id)
    assert len(events) == 1 and events[0].changes["attributes"]["new"] == {"version": "v1"}


async def test_restore_requires_original_live_system(api_client, api_user, inventory):
    types, _, _ = inventory
    system = await create_system(api_client, types["information_system"], "RESTORE-IS")
    member = await create_ci(api_client, types["server"], system, "member")
    deleted_member = await delete_ci(api_client, member)
    deleted_system = await delete_ci(api_client, system)
    response = await restore_ci(api_client, deleted_member)
    assert (
        response.status_code == 409
        and response.json()["detail"]["code"] == "membership_system_deleted"
    )
    api_user.roles = {Role.EDITOR}
    assert (await restore_ci(api_client, deleted_system)).status_code == 403
    api_user.roles = {Role.ADMIN}
    response = await restore_ci(api_client, deleted_system)
    assert response.status_code == 200, response.text
    assert response.json()["skipped_relations"][0]["reason"] == "endpoint_deleted"
    response = await restore_ci(api_client, deleted_member)
    assert response.status_code == 200, response.text
    assert response.json()["ci"]["is_id"] == system


async def test_orphan_cannot_restore(api_client, inventory, db):
    types, _, _ = inventory
    row = CI(
        type_id=types["server"],
        name="legacy-orphan",
        created_by="test",
        updated_by="test",
        deleted_at=datetime.now(UTC),
    )
    db.add(row)
    await db.commit()
    response = await api_client.get(f"/api/v1/cis/{row.id}/deleted")
    assert response.status_code == 200 and response.json()["is_id"] is None
    response = await restore_ci(api_client, response.json())
    assert (
        response.status_code == 409 and response.json()["detail"]["code"] == "membership_conflict"
    )


async def test_parallel_restores_restore_shared_link_once(database_url):
    engine = create_async_engine(database_url)
    app = create_app()
    ci_ids = []

    async def session_override():
        async with AsyncSession(engine, expire_on_commit=False) as session:
            yield session

    async def user_override():
        return User("restore-parallel", {Role.ADMIN})

    app.dependency_overrides[get_session] = session_override
    app.dependency_overrides[current_user] = user_override
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            types = {
                item["code"]: item["id"] for item in (await client.get("/api/v1/ci-types")).json()
            }
            rtypes = {
                item["code"]: item["id"]
                for item in (await client.get("/api/v1/relation-types")).json()
            }
            systems = (
                await client.get("/api/v1/cis", params={"type_id": types["information_system"]})
            ).json()
            is_id = systems["items"][0]["id"]
            for suffix in ("first", "second"):
                ci_ids.append(
                    await create_ci(
                        client, types["server"], is_id, f"parallel-{suffix}-{uuid.uuid4()}"
                    )
                )
            relation_id = await create_relation(client, rtypes["depends_on"], *ci_ids)
            snapshots = [await delete_ci(client, ci_id) for ci_id in ci_ids]
            responses = await asyncio.wait_for(
                asyncio.gather(*[restore_ci(client, snapshot) for snapshot in snapshots]),
                timeout=15,
            )
            assert all(response.status_code == 200 for response in responses), [
                response.text for response in responses
            ]
            assert (
                sum(
                    relation_id in response.json()["restored_relation_ids"]
                    for response in responses
                )
                == 1
            )
            assert relation_id in await live_links(client, ci_ids[0])
            async with AsyncSession(engine) as session:
                assert len(await restore_events(session, "relation", relation_id)) == 1
    finally:
        # Независимые транзакции теста коммитятся, поэтому удаляем только их тестовые записи.
        async with engine.begin() as connection:
            ids = [uuid.UUID(ci_id) for ci_id in ci_ids]
            linked = or_(Relation.source_id.in_(ids), Relation.target_id.in_(ids))
            relation_ids = [
                str(item)
                for item in (await connection.scalars(select(Relation.id).where(linked))).all()
            ]
            await connection.execute(
                delete(AuditEvent).where(
                    or_(
                        (AuditEvent.entity == "ci") & AuditEvent.entity_id.in_(ci_ids),
                        (AuditEvent.entity == "relation") & AuditEvent.entity_id.in_(relation_ids),
                    )
                )
            )
            await connection.execute(delete(Relation).where(linked))
            await connection.execute(delete(CI).where(CI.id.in_(ids)))
        await engine.dispose()
