"""E2.5: предпросмотр, повторная проверка и аудит удаления атрибутов (FR-6, FR-32)."""

import asyncio
from copy import deepcopy

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.security import Role
from app.models import AuditEvent, CIType, RelationType
from app.services.schema_changes import removed_values


def test_removed_values_preserve_json_values_and_nested_paths():
    original = {
        "a": None,
        "b": False,
        "c": 0,
        "nested": [{"legacy.field": [1, {"value": True}], "unchanged": "text"}],
        "object": {"value": False},
    }
    pruned = {"nested": [{"unchanged": "text"}]}
    assert [item.model_dump() for item in removed_values(original, pruned)] == [
        {"field": "a", "value": None},
        {"field": "b", "value": False},
        {"field": "c", "value": 0},
        {"field": "nested.0.legacy.field", "value": [1, {"value": True}]},
        {"field": "object", "value": {"value": False}},
    ]


@pytest.fixture
async def inventory(api_client):
    ci_types = {
        item["code"]: item["id"] for item in (await api_client.get("/api/v1/ci-types")).json()
    }
    systems = (
        await api_client.get("/api/v1/cis", params={"type_id": ci_types["information_system"]})
    ).json()
    return ci_types, systems["items"][0]["id"]


async def create_ci(api_client, type_id, is_id, name, attributes):
    response = await api_client.post(
        "/api/v1/cis",
        json={
            "type_id": type_id,
            "is_id": is_id,
            "name": name,
            "attributes": attributes,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def create_ci_type(api_client, schema):
    response = await api_client.post(
        "/api/v1/ci-types",
        json={
            "code": "schema_test",
            "name": "Schema test",
            "attribute_schema": schema,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def confirmation(report):
    return {
        "confirmation_token": report["confirmation_token"],
        "confirm_removed_count": report["affected_count"],
    }


async def updates(db, entity, entity_id):
    return (
        await db.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.entity == entity,
                AuditEvent.entity_id == str(entity_id),
                AuditEvent.action == "update",
            )
            .order_by(AuditEvent.id)
        )
    ).all()


async def test_ci_preview_recheck_and_confirmed_removal(api_client, api_user, inventory, db):
    _, is_id = inventory
    old_schema = {
        "type": "object",
        "properties": {
            "version": {"type": "string"},
            "legacy.field": {"type": "string"},
        },
    }
    type_id = await create_ci_type(api_client, old_schema)
    url = f"/api/v1/ci-types/{type_id}"
    ci_id = await create_ci(
        api_client, type_id, is_id, "affected", {"version": "v1", "legacy.field": "old"}
    )
    other_id = await create_ci(api_client, type_id, is_id, "unaffected", {"version": "v2"})
    old = (await api_client.get(f"/api/v1/cis/{ci_id}")).json()
    other = (await api_client.get(f"/api/v1/cis/{other_id}")).json()
    proposed = {
        "attribute_schema": {
            "type": "object",
            "properties": {
                "version": {"type": "string"},
                "new_field": {"type": "string", "default": "never stored"},
            },
            "additionalProperties": False,
        }
    }
    api_user.roles = {Role.EDITOR}
    assert (await api_client.post(f"{url}/preview", json=proposed)).status_code == 403
    api_user.roles = {Role.ADMIN}
    response = await api_client.post(f"{url}/preview", json=proposed)
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["compatible"] and preview["affected_count"] == 1
    assert preview["removals"] == [
        {
            "id": ci_id,
            "name": "affected",
            "fields": ["legacy.field"],
            "values": [{"field": "legacy.field", "value": "old"}],
        }
    ]
    assert (await api_client.get(f"/api/v1/cis/{ci_id}")).json() == old
    assert not await updates(db, "ci", ci_id)
    response = await api_client.patch(url, json=proposed)
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == preview
    response = await api_client.patch(
        url, json=proposed, params={**confirmation(preview), "confirm_removed_count": 2}
    )
    assert response.status_code == 409, response.text
    # Значение изменилось: подтверждение устарело даже при прежнем числе записей.
    response = await api_client.patch(
        f"/api/v1/cis/{ci_id}",
        json={
            "attributes": {"version": "v1", "legacy.field": "changed"},
            "updated_at": old["updated_at"],
        },
    )
    assert response.status_code == 200, response.text
    before_removal_timestamp = response.json()["updated_at"]
    response = await api_client.patch(url, json=proposed, params=confirmation(preview))
    assert response.status_code == 409, response.text
    fresh = response.json()["detail"]
    assert fresh["confirmation_token"] != preview["confirmation_token"]
    assert fresh["removals"][0]["values"] == [{"field": "legacy.field", "value": "changed"}]
    assert (await api_client.get(url)).json()["attribute_schema"] == old_schema
    api_user.username = "schema-admin"
    response = await api_client.patch(url, json=proposed, params=confirmation(fresh))
    assert response.status_code == 200, response.text
    assert response.json()["attribute_schema"] == proposed["attribute_schema"]
    result = (await api_client.get(f"/api/v1/cis/{ci_id}")).json()
    assert result["attributes"] == {"version": "v1"}
    assert result["updated_by"] == "schema-admin"
    assert result["updated_at"] != before_removal_timestamp
    stale = await api_client.patch(
        f"/api/v1/cis/{ci_id}",
        json={
            "description": "late edit",
            "updated_at": before_removal_timestamp,
        },
    )
    assert stale.status_code == 409 and stale.json()["detail"]["current"] == result
    assert (await api_client.get(f"/api/v1/cis/{other_id}")).json() == other
    events = await updates(db, "ci", ci_id)
    assert len(events) == 2
    assert events[-1].changes["attributes"] == {
        "old": {"version": "v1", "legacy.field": "changed"},
        "new": {"version": "v1"},
    }
    assert not await updates(db, "ci", other_id)
    assert len(await updates(db, "ci_type", type_id)) == 1


async def test_preview_compatible_but_new_conflict_blocks_apply(api_client, inventory, db):
    _, is_id = inventory
    old_schema = {"properties": {"version": {"type": "string"}}}
    type_id = await create_ci_type(api_client, old_schema)
    url = f"/api/v1/ci-types/{type_id}"
    await create_ci(api_client, type_id, is_id, "valid", {"version": "v1"})
    proposed = {"attribute_schema": {**old_schema, "required": ["version"]}}
    preview = (await api_client.post(f"{url}/preview", json=proposed)).json()
    assert preview["compatible"] and not preview["affected_count"]
    ci_id = await create_ci(api_client, type_id, is_id, "new-conflict", {})
    response = await api_client.patch(url, json=proposed)
    assert response.status_code == 409, response.text
    report = response.json()["detail"]
    assert not report["compatible"] and report["conflicts"][0]["id"] == ci_id
    assert "version" in report["conflicts"][0]["fields"]
    assert (await api_client.get(url)).json()["attribute_schema"] == old_schema
    assert not await updates(db, "ci_type", type_id)


async def test_network_schema_removal_and_key_preview(api_client, inventory, db):
    types, is_id = inventory
    source = await create_ci(api_client, types["vm"], is_id, "source", {"ip": "192.0.2.1"})
    target = await create_ci(api_client, types["vm"], is_id, "target", {"ip": "192.0.2.2"})
    relation_types = {
        item["code"]: item for item in (await api_client.get("/api/v1/relation-types")).json()
    }
    network = relation_types["network_flow"]
    url = f"/api/v1/relation-types/{network['id']}"
    extended = deepcopy(network["attribute_schema"])
    extended["properties"]["rules"]["items"]["properties"]["legacy"] = {"type": "string"}
    assert (await api_client.patch(url, json={"attribute_schema": extended})).status_code == 200
    rules = [
        {
            "protocol": "tcp",
            "port": "80",
            "description": "http",
            "source": "manual",
            "legacy": "old",
        },
        {"protocol": "tcp", "port": "443", "description": "https", "source": "manual"},
        {"protocol": "icmp", "description": "ping", "source": "manual"},
    ]
    response = await api_client.post(
        "/api/v1/relations",
        json={
            "type_id": network["id"],
            "source_id": source,
            "target_id": target,
            "attributes": {"rules": rules},
        },
    )
    assert response.status_code == 201, response.text
    relation_id = response.json()["id"]
    preview = (
        await api_client.post(f"{url}/preview", json={"key_attributes": ["protocol"]})
    ).json()
    assert not preview["compatible"] and "rules.1" in preview["conflicts"][0]["fields"]
    assert (await api_client.get(url)).json()["key_attributes"] == ["protocol", "port"]
    proposed = {"attribute_schema": network["attribute_schema"]}
    preview = (await api_client.post(f"{url}/preview", json=proposed)).json()
    assert preview["compatible"] and preview["affected_count"] == 1
    assert preview["removals"][0]["fields"] == ["rules.0.legacy"]
    assert preview["removals"][0]["values"] == [{"field": "rules.0.legacy", "value": "old"}]
    assert not await updates(db, "relation", relation_id)
    assert (await api_client.patch(url, json=proposed)).status_code == 409
    response = await api_client.patch(url, json=proposed, params=confirmation(preview))
    assert response.status_code == 200, response.text
    events = await updates(db, "relation", relation_id)
    assert len(events) == 1
    history = events[0].changes["attributes"]
    assert history["old"] == {"rules": rules}
    expected = deepcopy(rules)
    del expected[0]["legacy"]
    assert history["new"] == {"rules": expected}
    relations = (await api_client.get("/api/v1/relations", params={"ci_id": source})).json()
    assert next(item for item in relations if item["id"] == relation_id)["attributes"] == {
        "rules": expected
    }


async def test_new_relation_key_missing_in_live_record(api_client, inventory):
    types, is_id = inventory
    source = await create_ci(api_client, types["server"], is_id, "key-source", {})
    target = await create_ci(api_client, types["server"], is_id, "key-target", {})
    response = await api_client.post(
        "/api/v1/relation-types",
        json={
            "code": "key_test",
            "name": "Key test",
            "reverse_name": "Reverse",
            "attribute_schema": {
                "properties": {"channel": {"type": "string"}, "slot": {"type": "integer"}}
            },
            "key_attributes": ["channel"],
        },
    )
    assert response.status_code == 201, response.text
    type_id = response.json()["id"]
    url = f"/api/v1/relation-types/{type_id}"
    response = await api_client.post(
        "/api/v1/relations",
        json={
            "type_id": type_id,
            "source_id": source,
            "target_id": target,
            "attributes": {"channel": "one"},
        },
    )
    assert response.status_code == 201, response.text
    relation_id = response.json()["id"]
    proposed = {"key_attributes": ["slot"]}
    response = await api_client.post(f"{url}/preview", json=proposed)
    assert response.status_code == 200, response.text
    report = response.json()
    assert not report["compatible"]
    assert report["conflicts"][0]["id"] == relation_id
    assert "slot" in report["conflicts"][0]["fields"]
    response = await api_client.patch(url, json=proposed)
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == report
    assert (await api_client.get(url)).json()["key_attributes"] == ["channel"]


async def test_preview_does_not_wait_for_exclusive_type_locks(api_client, database_url):
    types = {item["code"]: item for item in (await api_client.get("/api/v1/ci-types")).json()}
    relations = {
        item["code"]: item for item in (await api_client.get("/api/v1/relation-types")).json()
    }
    vm = types["vm"]
    network = relations["network_flow"]
    proposed = deepcopy(vm["attribute_schema"])
    proposed["properties"]["extra"] = {"type": "string"}
    engine = create_async_engine(database_url)
    try:
        async with engine.begin() as connection:
            await connection.execute(
                select(CIType.id).where(CIType.id == vm["id"]).with_for_update()
            )
            await connection.execute(
                select(RelationType.id).where(RelationType.id == network["id"]).with_for_update()
            )
            ci_report = await asyncio.wait_for(
                api_client.post(
                    f"/api/v1/ci-types/{vm['id']}/preview",
                    json={"attribute_schema": proposed},
                ),
                timeout=3,
            )
            relation_report = await asyncio.wait_for(
                api_client.post(
                    f"/api/v1/relation-types/{network['id']}/preview",
                    json={"key_attributes": ["protocol"]},
                ),
                timeout=3,
            )
            assert ci_report.status_code == 200 and ci_report.json()["compatible"]
            assert relation_report.status_code == 200 and relation_report.json()["compatible"]
    finally:
        await engine.dispose()
