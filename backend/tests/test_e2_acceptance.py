"""Приёмка E2 через API: С7 (типы) и С8 (история), FR-5, FR-6, FR-7, FR-17."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.security import Role
from app.models import CI, AuditEvent
from app.services import audit


async def setup_system(client):
    types = {item["code"]: item["id"] for item in (await client.get("/api/v1/ci-types")).json()}
    rtypes = {
        item["code"]: item["id"] for item in (await client.get("/api/v1/relation-types")).json()
    }
    response = await client.post(
        "/api/v1/cis",
        json={
            "type_id": types["information_system"],
            "name": "Acceptance",
            "attributes": {
                "code": "ACCEPTANCE",
                "kind": "business",
                "criticality": "business_critical",
                "support_group": "team",
                "sla": "24x7",
            },
        },
    )
    assert response.status_code == 201, response.text
    system = response.json()["id"]
    response = await client.post(
        f"/api/v1/cis/{system}/editors", json={"username": "acceptance-editor"}
    )
    assert response.status_code == 201, response.text
    return types, rtypes, system


async def test_s7_new_type_and_relation_through_api(api_client, api_user):
    types, rtypes, system = await setup_system(api_client)
    schema = {
        "type": "object",
        "properties": {
            "version": {"type": "string"},
            "nodes": {"type": "integer", "minimum": 1},
            "distribution": {"enum": ["vanilla", "openshift", "rke2"]},
        },
        "required": ["version"],
    }
    response = await api_client.post(
        "/api/v1/ci-types",
        json={"code": "k8s_cluster", "name": "Kubernetes", "attribute_schema": schema},
    )
    assert response.status_code == 201, response.text
    cluster_type = response.json()["id"]
    response = await api_client.patch(
        f"/api/v1/relation-types/{rtypes['runs_on']}",
        json={"allowed_pairs": [{"source": "k8s_cluster", "target": "vm"}]},
    )
    assert response.status_code == 200, response.text
    api_user.username = "acceptance-editor"
    api_user.roles = {Role.EDITOR}
    response = await api_client.post(
        "/api/v1/cis",
        json={
            "type_id": cluster_type,
            "is_id": system,
            "name": "new-cluster",
            "attributes": {"nodes": 2},
        },
    )
    assert response.status_code == 422 and "version" in response.json()["detail"]["attributes"]
    response = await api_client.post(
        "/api/v1/cis",
        json={
            "type_id": cluster_type,
            "is_id": system,
            "name": "new-cluster",
            "attributes": {"version": "1.30", "nodes": 2, "distribution": "vanilla"},
        },
    )
    assert response.status_code == 201, response.text
    cluster = response.json()
    response = await api_client.post(
        "/api/v1/cis",
        json={
            "type_id": types["vm"],
            "is_id": system,
            "name": "k8s-host",
            "attributes": {"ip": "192.0.2.10"},
        },
    )
    assert response.status_code == 201, response.text
    vm_id = response.json()["id"]
    response = await api_client.post(
        "/api/v1/relations",
        json={"type_id": rtypes["runs_on"], "source_id": cluster["id"], "target_id": vm_id},
    )
    assert response.status_code == 201, response.text
    assert (
        await api_client.post(
            "/api/v1/relations",
            json={"type_id": rtypes["runs_on"], "source_id": vm_id, "target_id": cluster["id"]},
        )
    ).status_code == 422
    api_user.roles = {Role.ADMIN}
    url = f"/api/v1/ci-types/{cluster_type}"
    proposed = {
        "attribute_schema": {
            **schema,
            "properties": {**schema["properties"], "nodes": {"type": "integer", "minimum": 4}},
        }
    }
    response = await api_client.post(f"{url}/preview", json=proposed)
    assert response.status_code == 200 and not response.json()["compatible"]
    assert "nodes" in response.json()["conflicts"][0]["fields"]
    assert (await api_client.patch(url, json=proposed)).status_code == 409
    assert (await api_client.get(url)).json()["attribute_schema"] == schema
    assert (await api_client.delete(url)).status_code == 409


async def test_s8_ci_and_relation_history_with_audit_filters(api_client, api_user, db):
    types, rtypes, system = await setup_system(api_client)
    api_user.username = "acceptance-editor"
    api_user.roles = {Role.EDITOR}
    ids = []
    for name in ("history-vm", "related-vm", "unrelated-vm"):
        response = await api_client.post(
            "/api/v1/cis",
            json={
                "type_id": types["vm"],
                "is_id": system,
                "name": name,
                "attributes": {"ip": "192.0.2.10", "ram_gb": 4},
            },
        )
        assert response.status_code == 201, response.text
        ids.append(response.json()["id"])
    ci_id, related_id, unrelated_id = ids
    response = await api_client.post(
        "/api/v1/relations",
        json={"type_id": rtypes["depends_on"], "source_id": related_id, "target_id": ci_id},
    )
    assert response.status_code == 201, response.text
    relation_id = response.json()["id"]
    assert (await api_client.delete(f"/api/v1/relations/{relation_id}")).status_code == 204

    # Эмулируем изменение импортом через общий сервис аудита до реализации E6.
    record = await db.get(CI, uuid.UUID(ci_id))
    original = record.attributes
    record.attributes = {**original, "ram_gb": 8}
    record.updated_by = "import-user"
    import_id = uuid.uuid4()
    audit.record(
        db,
        entity="ci",
        entity_id=ci_id,
        action="update",
        actor="import-user",
        changes=audit.diff({"attributes": original}, {"attributes": record.attributes}),
        source="import",
        import_id=import_id,
    )
    await db.commit()
    event = await db.scalar(select(AuditEvent).where(AuditEvent.import_id == import_id))
    event.at = datetime(2026, 1, 10, 12, tzinfo=UTC)
    await db.commit()

    api_user.roles = {Role.VIEWER}
    response = await api_client.get(f"/api/v1/cis/{ci_id}/history")
    assert response.status_code == 200, response.text
    events = response.json()
    assert all(item["entity_id"] != unrelated_id for item in events)
    assert {item["action"] for item in events if item["entity_id"] == relation_id} == {
        "create",
        "delete",
    }
    imported = next(item for item in events if item["import_id"] == str(import_id))
    assert imported["source"] == "import" and imported["actor"] == "import-user"
    assert imported["changes"]["attributes"]["old"]["ram_gb"] == 4
    assert imported["changes"]["attributes"]["new"]["ram_gb"] == 8
    order = [(datetime.fromisoformat(item["at"]), item["id"]) for item in events]
    assert order == sorted(order, reverse=True)
    params = {
        "entity": "ci",
        "actor": "import-user",
        "since": event.at.isoformat(),
        "until": (event.at + timedelta(hours=1)).isoformat(),
    }
    assert (await api_client.get("/api/v1/audit", params=params)).json() == [imported]
    assert (await api_client.get(f"/api/v1/cis/{ci_id}/history", params=params)).json() == [
        imported
    ]
    assert (
        await api_client.get(
            "/api/v1/audit", params={"actor": "import-user", "until": event.at.isoformat()}
        )
    ).json() == []
    assert (
        await api_client.get(
            "/api/v1/audit",
            params={"since": "2026-01-11T00:00:00Z", "until": "2026-01-10T00:00:00Z"},
        )
    ).status_code == 422
    assert (
        await api_client.get(f"/api/v1/cis/{ci_id}/history", params={"limit": 1, "offset": 1})
    ).json() == events[1:2]
    system_history = (
        await api_client.get(f"/api/v1/cis/{system}/history", params={"entity": "is_editor"})
    ).json()
    assert (
        len(system_history) == 1
        and system_history[0]["changes"]["username"]["new"] == "acceptance-editor"
    )
    assert (await api_client.get(f"/api/v1/cis/{uuid.uuid4()}/history")).status_code == 404

    api_user.roles = {Role.EDITOR}
    assert (await api_client.delete(f"/api/v1/cis/{ci_id}")).status_code == 204
    api_user.roles = {Role.VIEWER}
    response = await api_client.get(f"/api/v1/cis/{ci_id}/history")
    assert response.status_code == 200
    assert any(
        item["entity_id"] == ci_id and item["action"] == "delete" for item in response.json()
    )
