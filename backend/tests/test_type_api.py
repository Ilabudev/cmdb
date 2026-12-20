"""E2.4: API типов CI и связей, настройки FR-32, аудит и права."""

from sqlalchemy import select

from app.core.security import Role
from app.models import AuditEvent


async def test_ci_type_crud_and_audit(api_client, api_user, db):
    payload = {
        "code": "k8s_cluster",
        "name": "Kubernetes",
        "attribute_schema": {
            "type": "object",
            "properties": {"version": {"type": "string"}},
            "required": ["version"],
        },
    }
    api_user.roles = {Role.EDITOR}
    assert (await api_client.post("/api/v1/ci-types", json=payload)).status_code == 403
    api_user.roles = {Role.ADMIN}
    response = await api_client.post("/api/v1/ci-types", json=payload)
    assert response.status_code == 201, response.text
    type_id = response.json()["id"]
    assert (await api_client.post("/api/v1/ci-types", json=payload)).status_code == 409
    response = await api_client.patch(
        f"/api/v1/ci-types/{type_id}", json={"name": "Kubernetes cluster"}
    )
    assert response.status_code == 200, response.text
    api_user.roles = {Role.VIEWER}
    assert (await api_client.get(f"/api/v1/ci-types/{type_id}")).json()[
        "name"
    ] == "Kubernetes cluster"
    assert (await api_client.delete(f"/api/v1/ci-types/{type_id}")).status_code == 403
    api_user.roles = {Role.ADMIN}
    assert (await api_client.delete(f"/api/v1/ci-types/{type_id}")).status_code == 204
    assert (await api_client.get(f"/api/v1/ci-types/{type_id}")).status_code == 404
    events = (
        await db.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.entity == "ci_type",
                AuditEvent.entity_id == str(type_id),
            )
            .order_by(AuditEvent.id)
        )
    ).all()
    assert [event.action for event in events] == ["create", "update", "delete"]
    assert events[1].changes["name"]["new"] == "Kubernetes cluster"


async def test_relation_type_configuration_and_audit(api_client, api_user, db):
    payload = {
        "code": "connects_via",
        "name": "подключается",
        "reverse_name": "подключает",
        "allowed_pairs": [{"source": "vm", "target": "server"}],
        "attribute_schema": {"type": "object", "properties": {"channel": {"type": "string"}}},
        "key_attributes": ["channel"],
    }
    assert (
        await api_client.post(
            "/api/v1/relation-types", json={**payload, "key_attributes": ["unknown"]}
        )
    ).status_code == 422
    assert (
        await api_client.post(
            "/api/v1/relation-types",
            json={**payload, "allowed_pairs": [{"source": "unknown", "target": "vm"}]},
        )
    ).status_code == 422
    api_user.roles = {Role.EDITOR}
    assert (await api_client.post("/api/v1/relation-types", json=payload)).status_code == 403
    api_user.roles = {Role.ADMIN}
    response = await api_client.post("/api/v1/relation-types", json=payload)
    assert response.status_code == 201, response.text
    type_id = response.json()["id"]
    assert response.json()["attribute_schema"] == payload["attribute_schema"]
    assert response.json()["key_attributes"] == ["channel"]
    response = await api_client.patch(
        f"/api/v1/relation-types/{type_id}", json={"key_attributes": [], "propagates_impact": False}
    )
    assert response.status_code == 200, response.text
    assert response.json()["key_attributes"] == []
    api_user.roles = {Role.VIEWER}
    assert (await api_client.get(f"/api/v1/relation-types/{type_id}")).status_code == 200
    assert (
        await api_client.patch(f"/api/v1/relation-types/{type_id}", json={"name": "new"})
    ).status_code == 403
    api_user.roles = {Role.ADMIN}
    assert (await api_client.delete(f"/api/v1/relation-types/{type_id}")).status_code == 204
    events = (
        await db.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.entity == "relation_type",
                AuditEvent.entity_id == str(type_id),
            )
            .order_by(AuditEvent.id)
        )
    ).all()
    assert [event.action for event in events] == ["create", "update", "delete"]
    assert events[1].changes["key_attributes"] == {"old": ["channel"], "new": []}


async def test_system_types_and_invalid_schemas(api_client):
    ci_types = {item["code"]: item for item in (await api_client.get("/api/v1/ci-types")).json()}
    rtypes = {
        item["code"]: item for item in (await api_client.get("/api/v1/relation-types")).json()
    }
    assert rtypes["network_flow"]["key_attributes"] == ["protocol", "port"]
    assert (await api_client.delete(f"/api/v1/ci-types/{ci_types['vm']['id']}")).status_code == 409
    assert (
        await api_client.delete(f"/api/v1/relation-types/{rtypes['network_flow']['id']}")
    ).status_code == 409
    assert (
        await api_client.patch(
            f"/api/v1/relation-types/{rtypes['network_flow']['id']}", json={"allowed_pairs": []}
        )
    ).status_code == 422
    assert (
        await api_client.patch(
            f"/api/v1/relation-types/{rtypes['member_of']['id']}", json={"allowed_pairs": []}
        )
    ).status_code == 422
    assert (
        await api_client.patch(
            f"/api/v1/ci-types/{ci_types['vm']['id']}", json={"attribute_schema": {"type": "bogus"}}
        )
    ).status_code == 422


async def test_type_in_use_and_key_validation(api_client):
    ci_types = {
        item["code"]: item["id"] for item in (await api_client.get("/api/v1/ci-types")).json()
    }
    systems = (
        await api_client.get("/api/v1/cis", params={"type_id": ci_types["information_system"]})
    ).json()
    is_id = systems["items"][0]["id"]
    response = await api_client.post(
        "/api/v1/ci-types", json={"code": "new_device", "name": "Device"}
    )
    assert response.status_code == 201, response.text
    type_id = response.json()["id"]
    response = await api_client.post(
        "/api/v1/cis", json={"type_id": type_id, "is_id": is_id, "name": "device-one"}
    )
    assert response.status_code == 201, response.text
    ci_id = response.json()["id"]
    other = await api_client.post(
        "/api/v1/cis", json={"type_id": type_id, "is_id": is_id, "name": "device-two"}
    )
    assert other.status_code == 201, other.text
    assert (await api_client.delete(f"/api/v1/ci-types/{type_id}")).status_code == 409
    response = await api_client.post(
        "/api/v1/relation-types",
        json={
            "code": "uses_channel",
            "name": "uses",
            "reverse_name": "used by",
            "attribute_schema": {"properties": {"channel": {"type": "string"}}},
            "key_attributes": ["channel"],
        },
    )
    assert response.status_code == 201, response.text
    rtype_id = response.json()["id"]
    relation = {"type_id": rtype_id, "source_id": ci_id, "target_id": other.json()["id"]}
    response = await api_client.post("/api/v1/relations", json=relation)
    assert response.status_code == 422, response.text
    response = await api_client.post(
        "/api/v1/relations", json={**relation, "attributes": {"channel": "one"}}
    )
    assert response.status_code == 201, response.text
    assert (await api_client.delete(f"/api/v1/relation-types/{rtype_id}")).status_code == 409
    response = await api_client.patch(
        f"/api/v1/relation-types/{rtype_id}",
        json={"allowed_pairs": [{"source": "vm", "target": "server"}]},
    )
    assert response.status_code == 409, response.text
    response = await api_client.patch(
        f"/api/v1/ci-types/{type_id}", json={"attribute_schema": {"required": ["missing"]}}
    )
    assert response.status_code == 409, response.text


async def test_network_rule_key_changes_are_validated(api_client):
    ci_types = {
        item["code"]: item["id"] for item in (await api_client.get("/api/v1/ci-types")).json()
    }
    systems = (
        await api_client.get("/api/v1/cis", params={"type_id": ci_types["information_system"]})
    ).json()
    is_id = systems["items"][0]["id"]
    vm_ids = []
    for name, ip in [("net-source", "192.0.2.10"), ("net-target", "192.0.2.11")]:
        response = await api_client.post(
            "/api/v1/cis",
            json={
                "type_id": ci_types["vm"],
                "is_id": is_id,
                "name": name,
                "attributes": {"ip": ip},
            },
        )
        assert response.status_code == 201, response.text
        vm_ids.append(response.json()["id"])
    rtypes = {
        item["code"]: item["id"] for item in (await api_client.get("/api/v1/relation-types")).json()
    }
    type_id = rtypes["network_flow"]
    relation = {"type_id": type_id, "source_id": vm_ids[0], "target_id": vm_ids[1]}
    rules = [
        {"protocol": "tcp", "port": "80", "description": "http", "source": "manual"},
        {"protocol": "tcp", "port": "443", "description": "https", "source": "manual"},
    ]
    response = await api_client.post(
        "/api/v1/relations", json={**relation, "attributes": {"rules": rules}}
    )
    assert response.status_code == 201, response.text
    response = await api_client.patch(
        f"/api/v1/relation-types/{type_id}", json={"key_attributes": ["protocol"]}
    )
    assert response.status_code == 409, response.text
    assert "rules.1" in response.json()["detail"]["conflicts"][0]["fields"]
    response = await api_client.patch(
        f"/api/v1/relation-types/{type_id}", json={"key_attributes": ["protocol", "description"]}
    )
    assert response.status_code == 200, response.text
    assert response.json()["key_attributes"] == ["protocol", "description"]
