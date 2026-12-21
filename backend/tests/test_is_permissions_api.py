"""FR-16, FR-19–FR-22: сценарий С12 и проверки прав через API."""

import uuid

import pytest
from sqlalchemy import select

from app.core.security import Role
from app.models import CI, AuditEvent, Relation, RelationType
from app.models.relation import MEMBER_OF_ID


@pytest.fixture
async def systems(api_client, api_user):
    types = {item["code"]: item["id"] for item in (await api_client.get("/api/v1/ci-types")).json()}
    ids = []
    for code in ("BILLING", "MONITORING"):
        response = await api_client.post(
            "/api/v1/cis",
            json={
                "type_id": types["information_system"],
                "name": code,
                "attributes": {
                    "code": code,
                    "kind": "business",
                    "criticality": "business_critical",
                },
            },
        )
        assert response.status_code == 201, response.text
        ids.append(response.json()["id"])
    response = await api_client.post(f"/api/v1/cis/{ids[0]}/editors", json={"username": "operator"})
    assert response.status_code == 201, response.text
    return types, ids


async def create_server(api_client, types, is_id, name="server"):
    return await api_client.post(
        "/api/v1/cis",
        json={
            "type_id": types["server"],
            "is_id": is_id,
            "name": name,
        },
    )


async def test_s12_access_and_membership(api_client, api_user, systems, db):
    types, (own_id, other_id) = systems
    api_user.username = "operator"
    api_user.roles = {Role.EDITOR}
    assert (await create_server(api_client, types, other_id)).status_code == 403
    assert (await create_server(api_client, types, None)).status_code == 422
    assert (
        await api_client.post(
            "/api/v1/cis",
            json={
                "type_id": types["information_system"],
                "name": "forbidden",
            },
        )
    ).status_code == 403
    assert (
        await api_client.patch(
            f"/api/v1/cis/{own_id}",
            json={
                "name": "forbidden",
                "updated_at": (await api_client.get(f"/api/v1/cis/{own_id}")).json()["updated_at"],
            },
        )
    ).status_code == 403
    assert (
        await api_client.post(f"/api/v1/cis/{own_id}/editors", json={"username": "another"})
    ).status_code == 403

    response = await create_server(api_client, types, own_id)
    assert response.status_code == 201, response.text
    ci_id = response.json()["id"]
    current_timestamp = response.json()["updated_at"]
    membership = await db.scalar(
        select(Relation).where(
            Relation.source_id == uuid.UUID(ci_id),
            Relation.type_id == MEMBER_OF_ID,
        )
    )
    assert str(membership.target_id) == own_id
    response = await api_client.patch(
        f"/api/v1/cis/{ci_id}", json={"description": "changed", "updated_at": current_timestamp}
    )
    assert response.status_code == 200, response.text
    current_timestamp = response.json()["updated_at"]
    assert (
        await api_client.patch(
            f"/api/v1/cis/{ci_id}", json={"is_id": other_id, "updated_at": current_timestamp}
        )
    ).status_code == 422
    assert (await api_client.delete(f"/api/v1/relations/{membership.id}")).status_code == 409
    api_user.roles = {Role.ADMIN}
    assert (await api_client.delete(f"/api/v1/cis/{own_id}")).status_code == 409
    assert (await api_client.delete(f"/api/v1/cis/{own_id}/editors/operator")).status_code == 204
    api_user.roles = {Role.EDITOR}
    assert (await api_client.get(f"/api/v1/cis/{ci_id}")).status_code == 200
    assert (
        await api_client.patch(
            f"/api/v1/cis/{ci_id}", json={"description": "denied", "updated_at": current_timestamp}
        )
    ).status_code == 403
    assert (await api_client.delete(f"/api/v1/cis/{ci_id}")).status_code == 403
    events = (
        await db.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.entity == "is_editor",
                AuditEvent.entity_id == own_id,
            )
            .order_by(AuditEvent.id)
        )
    ).all()
    assert [event.action for event in events] == ["create", "delete"]


async def test_relation_permissions_and_cascade_audit(api_client, api_user, systems, db):
    types, (own_id, other_id) = systems
    source = (await create_server(api_client, types, own_id, "source")).json()["id"]
    target = (await create_server(api_client, types, other_id, "target")).json()["id"]
    rtype = await db.scalar(select(RelationType.id).where(RelationType.code == "depends_on"))
    api_user.roles = {Role.EDITOR}
    api_user.username = "operator"
    assert (
        await api_client.post(
            "/api/v1/relations",
            json={
                "type_id": rtype,
                "source_id": target,
                "target_id": source,
            },
        )
    ).status_code == 403
    response = await api_client.post(
        "/api/v1/relations",
        json={
            "type_id": rtype,
            "source_id": source,
            "target_id": target,
        },
    )
    assert response.status_code == 201, response.text
    outgoing = response.json()["id"]
    api_user.roles = {Role.ADMIN}
    reverse = (
        await api_client.post(
            "/api/v1/relations",
            json={
                "type_id": rtype,
                "source_id": target,
                "target_id": source,
            },
        )
    ).json()["id"]
    api_user.roles = {Role.EDITOR}
    assert (await api_client.delete(f"/api/v1/relations/{reverse}")).status_code == 403
    assert (await api_client.delete(f"/api/v1/cis/{source}")).status_code == 204
    for relation_id in (outgoing, reverse):
        relation = await db.get(Relation, uuid.UUID(relation_id))
        assert relation.deleted_at is not None
        event = await db.scalar(
            select(AuditEvent).where(
                AuditEvent.entity == "relation",
                AuditEvent.entity_id == relation_id,
                AuditEvent.action == "delete",
            )
        )
        assert event.actor == "operator"
        assert event.changes["deleted_at"]["old"] is None


async def test_unchanged_ci_and_type_do_not_change_metadata(api_client, api_user, systems, db):
    types, (own_id, _) = systems
    response = await create_server(api_client, types, own_id)
    old = response.json()
    ci_id = old["id"]
    ci = await db.get(CI, uuid.UUID(ci_id))
    old_version = ci.version
    api_user.username = "operator"
    api_user.roles = {Role.EDITOR}
    response = await api_client.patch(
        f"/api/v1/cis/{ci_id}", json={"name": old["name"], "updated_at": old["updated_at"]}
    )
    assert response.status_code == 200, response.text
    assert response.json() == old
    assert ci.version == old_version
    assert (
        await db.scalar(
            select(AuditEvent).where(
                AuditEvent.entity == "ci",
                AuditEvent.entity_id == ci_id,
                AuditEvent.action == "update",
            )
        )
        is None
    )
    api_user.roles = {Role.ADMIN}
    r = await api_client.get(f"/api/v1/ci-types/{types['server']}")
    response = await api_client.patch(
        f"/api/v1/ci-types/{types['server']}", json={"name": r.json()["name"]}
    )
    assert response.status_code == 200, response.text
    assert (
        await db.scalar(
            select(AuditEvent).where(
                AuditEvent.entity == "ci_type",
                AuditEvent.entity_id == str(types["server"]),
                AuditEvent.action == "update",
            )
        )
        is None
    )


async def test_system_code_unique_among_live_systems(api_client, systems):
    types, (own_id, other_id) = systems
    attrs = {"code": "BILLING", "kind": "business", "criticality": "office"}
    body = {"type_id": types["information_system"], "name": "another", "attributes": attrs}
    response = await api_client.post("/api/v1/cis", json=body)
    assert response.status_code == 409, response.text
    assert "code" in response.json()["detail"]["attributes"]
    timestamp = (await api_client.get(f"/api/v1/cis/{other_id}")).json()["updated_at"]
    response = await api_client.patch(
        f"/api/v1/cis/{other_id}", json={"attributes": attrs, "updated_at": timestamp}
    )
    assert response.status_code == 409, response.text
    assert (await api_client.delete(f"/api/v1/cis/{own_id}")).status_code == 204
    response = await api_client.patch(
        f"/api/v1/cis/{other_id}", json={"attributes": attrs, "updated_at": timestamp}
    )
    assert response.status_code == 200, response.text
    assert response.json()["attributes"]["code"] == "BILLING"
