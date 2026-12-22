"""US-F01-01–04: интеграционные проверки реестра ИС (FR-2, FR-19–22)."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.core.security import Role
from app.models import CI, Relation
from app.models.relation import MEMBER_OF_ID

URL = "/api/v1/information-systems"


@pytest.fixture
async def registry(api_client, db):
    types = {item["code"]: item["id"] for item in (await api_client.get("/api/v1/ci-types")).json()}

    async def create_system(code, name, kind, criticality, status="active"):
        response = await api_client.post(
            "/api/v1/cis",
            json={
                "type_id": types["information_system"],
                "name": name,
                "status": status,
                "attributes": {"code": code, "kind": kind, "criticality": criticality},
            },
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    billing = await create_system("F01_BILL", "F01 Биллинг", "business", "mission_critical")
    archive = await create_system("F01_ARC", "F01 Архив", "business", "office", "decommissioned")
    infra = await create_system(
        "F01%INFRA", "F01 Инфраструктура", "infrastructure", "business_critical", "maintenance"
    )
    deleted = await create_system("F01_DEL", "F01 Удалена", "business", "office")
    assert (await api_client.delete(f"/api/v1/cis/{deleted}")).status_code == 204
    assert (
        await api_client.post(f"/api/v1/cis/{billing}/editors", json={"username": "operator"})
    ).status_code == 201
    for name, type_code, ci_status, system in (
        ("F01-live", "server", "active", billing),
        ("f01-retired", "vm", "decommissioned", billing),
        ("F01-deleted", "server", "active", billing),
        ("F01-detached", "server", "active", billing),
        ("F01-infra", "server", "active", infra),
    ):
        response = await api_client.post(
            "/api/v1/cis",
            json={
                "type_id": types[type_code],
                "is_id": system,
                "name": name,
                "status": ci_status,
                "attributes": {"ip": "192.0.2.45"} if type_code == "vm" else {},
            },
        )
        assert response.status_code == 201, response.text
        ci_id = uuid.UUID(response.json()["id"])
        if name == "F01-deleted":
            ci = await db.get(CI, ci_id)
            ci.deleted_at = datetime.now(UTC)
        elif name == "F01-detached":
            relation = await db.scalar(
                select(Relation).where(
                    Relation.source_id == ci_id, Relation.type_id == MEMBER_OF_ID
                )
            )
            relation.deleted_at = datetime.now(UTC)
    await db.flush()
    return billing, archive, infra, deleted


async def test_search_count_and_registry_total(api_client, registry):
    billing, archive, infra, deleted = registry
    result = await api_client.get(URL, params={"q": "  f01  "})
    assert result.status_code == 200, result.text
    page = result.json()
    assert page["total"] == 3
    assert page["registry_total"] >= 3
    assert page["limit"] == 50 and page["offset"] == 0
    rows = {item["id"]: item for item in page["items"]}
    assert set(rows) == {billing, archive, infra}
    assert deleted not in rows
    assert rows[billing] == {
        "id": billing,
        "code": "F01_BILL",
        "name": "F01 Биллинг",
        "kind": "business",
        "criticality": "mission_critical",
        "status": "active",
        "ci_count": 2,
    }
    assert rows[archive]["ci_count"] == 0
    assert rows[archive]["status"] == "decommissioned"
    assert rows[infra]["ci_count"] == 1
    for query, expected in (
        ("бИЛЛинг", [billing]),
        ("_bill", [billing]),
        ("%", [infra]),
        ("отсутствует", []),
    ):
        found = (await api_client.get(URL, params={"q": query})).json()
        assert [row["id"] for row in found["items"]] == expected
        assert found["total"] == len(expected)
        assert found["registry_total"] == page["registry_total"]


async def test_multifilter_and_permissions(api_client, api_user, registry):
    billing, archive, infra, _ = registry
    params = [
        ("q", "F01"),
        ("kind", "business"),
        ("kind", "infrastructure"),
        ("criticality", "business_critical"),
        ("criticality", "mission_critical"),
        ("status", "active"),
        ("status", "maintenance"),
    ]
    response = await api_client.get(URL, params=params)
    assert response.status_code == 200, response.text
    assert {row["id"] for row in response.json()["items"]} == {billing, infra}
    api_user.username = "operator"
    for role, expected in [
        (Role.VIEWER, set()),
        (Role.EDITOR, {billing}),
        (Role.ADMIN, {billing, infra}),
    ]:
        api_user.roles = {role}
        full = await api_client.get(URL, params={"q": "F01"})
        assert {row["id"] for row in full.json()["items"]} == {billing, archive, infra}
        filtered = await api_client.get(URL, params=params + [("editable_only", "true")])
        assert {row["id"] for row in filtered.json()["items"]} == expected
        assert filtered.json()["total"] == len(expected)
        assert filtered.json()["registry_total"] == full.json()["registry_total"]
    api_user.roles = {Role.EDITOR}
    api_user.username = "unassigned"
    assert (await api_client.get(URL, params={"editable_only": True})).json()["total"] == 0
    api_user.username = "operator"
    api_user.roles = {Role.ADMIN}
    assert (await api_client.delete(f"/api/v1/cis/{billing}/editors/operator")).status_code == 204
    api_user.roles = {Role.EDITOR}
    assert (await api_client.get(URL, params={"editable_only": True})).json()["total"] == 0
    api_user.roles = set()
    assert (await api_client.get(URL)).status_code == 403


async def test_sort_and_pagination(api_client, registry):
    billing, archive, infra, _ = registry
    for direction, expected in [
        ("asc", [archive, infra, billing]),
        ("desc", [billing, infra, archive]),
    ]:
        page = (
            await api_client.get(
                URL, params={"q": "F01", "sort_by": "ci_count", "sort_direction": direction}
            )
        ).json()
        assert [row["id"] for row in page["items"]] == expected
    for column in ("name", "code", "kind", "criticality", "status", "ci_count"):
        for direction in ("asc", "desc"):
            params = {"q": "F01", "sort_by": column, "sort_direction": direction}
            first = (await api_client.get(URL, params=params)).json()
            second = (await api_client.get(URL, params=params)).json()
            assert first == second
            assert len(first["items"]) == 3
            offset = (await api_client.get(URL, params={**params, "offset": 2, "limit": 25})).json()
            assert offset["items"] == first["items"][2:]
            assert offset["total"] == 3
            assert offset["limit"] == 25 and offset["offset"] == 2
    empty = (await api_client.get(URL, params={"q": "F01", "offset": 100, "limit": 100})).json()
    assert empty["items"] == [] and empty["total"] == 3


async def test_page_boundaries_and_stable_sort(api_client):
    types = {item["code"]: item["id"] for item in (await api_client.get("/api/v1/ci-types")).json()}
    for index in range(30):
        response = await api_client.post(
            "/api/v1/cis",
            json={
                "type_id": types["information_system"],
                "name": f"F01-page-{index:02}",
                "attributes": {
                    "code": f"F01-PAGE-{index:02}",
                    "kind": "business",
                    "criticality": "office",
                },
            },
        )
        assert response.status_code == 201, response.text

    query = {"q": "F01-page", "sort_by": "ci_count"}
    full = (await api_client.get(URL, params=query)).json()
    first = (await api_client.get(URL, params={**query, "limit": 25})).json()
    last = (await api_client.get(URL, params={**query, "limit": 25, "offset": 25})).json()
    assert full["total"] == first["total"] == last["total"] == 30
    assert len(first["items"]) == 25 and len(last["items"]) == 5
    assert first["items"] + last["items"] == full["items"]
    assert len({item["id"] for item in full["items"]}) == 30
    for direction, order in [("asc", sorted), ("desc", lambda x: sorted(x, reverse=True))]:
        params = {**query, "sort_by": "name", "sort_direction": direction}
        names = [
            item["name"] for item in (await api_client.get(URL, params=params)).json()["items"]
        ]
        assert names == order(names)


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 10},
        {"limit": 101},
        {"offset": -1},
        {"kind": "unknown"},
        {"criticality": "unknown"},
        {"status": "unknown"},
        {"editable_only": "unknown"},
        {"sort_by": "unknown"},
        {"sort_direction": "unknown"},
    ],
)
async def test_invalid_filter_values(api_client, params):
    assert (await api_client.get(URL, params=params)).status_code == 422
