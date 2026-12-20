"""Проверка изоляции записей даже после commit внутри API."""

import pytest


@pytest.mark.parametrize("attempt", [1, 2])
async def test_api_commit_is_rolled_back(api_client, attempt):
    types = (await api_client.get("/api/v1/ci-types")).json()
    vm_type = next(item for item in types if item["code"] == "vm")
    is_type = next(item for item in types if item["code"] == "information_system")
    systems = (await api_client.get("/api/v1/cis", params={"type_id": is_type["id"]})).json()
    system = next(item for item in systems["items"] if item["attributes"]["code"] == "INFRA")
    response = await api_client.post(
        "/api/v1/cis",
        json={
            "name": "fixture-test-vm",
            "type_id": vm_type["id"],
            "is_id": system["id"],
            "attributes": {"ip": "192.0.2.1"},
        },
    )
    assert response.status_code == 201, response.text
    result = await api_client.get(f"/api/v1/cis/{response.json()['id']}")
    assert result.status_code == 200
