"""Проверка изоляции записей даже после commit внутри API."""

import pytest


@pytest.mark.parametrize("attempt", [1, 2])
async def test_api_commit_is_rolled_back(api_client, attempt):
    types = (await api_client.get("/api/v1/ci-types")).json()
    vm_type = next(item for item in types if item["code"] == "vm")
    response = await api_client.post(
        "/api/v1/cis",
        json={
            "name": "fixture-test-vm",
            "type_id": vm_type["id"],
            "attributes": {"ip": "192.0.2.1"},
        },
    )
    assert response.status_code == 201, response.text
    result = await api_client.get(f"/api/v1/cis/{response.json()['id']}")
    assert result.status_code == 200
