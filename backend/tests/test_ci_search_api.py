"""E2.10: поисковые режимы, фильтры и пагинация PostgreSQL (FR-2, FR-29)."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from app.models import CI, Relation
from app.models.relation import MEMBER_OF_ID


@pytest.fixture
async def inventory(api_client):
    types = {item["code"]: item["id"] for item in (await api_client.get("/api/v1/ci-types")).json()}
    systems = []
    for code in ("SEARCH-ONE", "SEARCH-TWO"):
        result = await api_client.post(
            "/api/v1/cis",
            json={
                "type_id": types["information_system"],
                "name": code,
                "attributes": {"code": code, "kind": "business", "criticality": "office"},
            },
        )
        assert result.status_code == 201, result.text
        systems.append(result.json()["id"])
    return types, systems


async def create_ci(client, type_id, is_id, name, **fields):
    response = await client.post(
        "/api/v1/cis", json={"type_id": type_id, "is_id": is_id, "name": name, **fields}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def list_page(client, **params):
    response = await client.get("/api/v1/cis", params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def ids(client, **params):
    return {item["id"] for item in (await list_page(client, **params))["items"]}


async def test_filters_combine_or_within_field_and_and_between_fields(api_client, inventory):
    types, (first, second) = inventory
    a = await create_ci(
        api_client,
        types["vm"],
        first,
        "vm-a",
        status="active",
        tags=["prod"],
        attributes={"ip": "192.0.2.1"},
        owner="alice",
    )
    b = await create_ci(
        api_client,
        types["vm"],
        first,
        "vm-b",
        status="maintenance",
        tags=["critical"],
        attributes={"ip": "192.0.2.2"},
        owner="bob",
    )
    await create_ci(
        api_client,
        types["vm"],
        first,
        "vm-c",
        status="planned",
        tags=["prod"],
        attributes={"ip": "192.0.2.3"},
    )
    d = await create_ci(
        api_client,
        types["vm"],
        second,
        "vm-d",
        status="active",
        tags=["prod"],
        attributes={"ip": "192.0.2.4"},
        owner="alice",
    )
    e = await create_ci(
        api_client, types["server"], first, "server-e", status="active", tags=["prod"], owner="bob"
    )
    await create_ci(
        api_client, types["server"], first, "server-f", status="active", tags=["test"], owner="bob"
    )
    removed = await create_ci(
        api_client, types["server"], first, "removed", status="active", tags=["prod"], owner="alice"
    )
    assert (await api_client.delete(f"/api/v1/cis/{removed}")).status_code == 204
    filters = {
        "type_id": [types["vm"], types["server"]],
        "status": ["active", "maintenance"],
        "tag": ["prod", "critical"],
        "owner": ["alice", "bob"],
    }
    assert await ids(api_client, **filters, is_id=[first]) == {a, b, e}
    assert await ids(api_client, **filters, is_id=[first, second]) == {a, b, d, e}
    assert await ids(api_client, type_id=[types["vm"]], is_id=[first], status=["maintenance"]) == {
        b
    }


async def test_search_modes_are_exact_and_contains_is_literal(api_client, inventory):
    types, (first, _) = inventory
    vm = await create_ci(
        api_client,
        types["vm"],
        first,
        "Node.EXAMPLE",
        attributes={"ip": "2001:0db8:0:0:0:0:0:1"},
        itsm_key="ITSM-100",
        description="Application 100%",
    )
    other = await create_ci(
        api_client,
        types["vm"],
        first,
        "node.example.net",
        attributes={"ip": "192.0.2.10"},
        itsm_key="ITSM-1000",
    )
    literal = await create_ci(
        api_client, types["server"], first, "literal_100%", attributes={"ip": "broken"}
    )
    await create_ci(api_client, types["server"], first, "literalX100Y")
    assert await ids(api_client, is_id=first, q="NODE", search_mode="name_description") == {
        vm,
        other,
    }
    assert await ids(api_client, is_id=first, q="100%") == {vm, literal}
    assert await ids(api_client, is_id=first, q="literal_") == {literal}
    assert await ids(api_client, q="NODE.EXAMPLE.", search_mode="dns_name") == {vm}
    assert await ids(api_client, name="NODE.EXAMPLE") == {vm}
    assert await ids(api_client, q="2001:db8::1", search_mode="ip") == {vm}
    assert await ids(api_client, ip="192.0.2.10") == {other}
    assert await ids(api_client, q="ITSM-100", search_mode="itsm_key") == {vm}
    assert await ids(api_client, itsm_key="ITSM-1000") == {other}
    assert not await ids(api_client, q="ITSM-10", search_mode="itsm_key")
    assert (
        await api_client.get("/api/v1/cis", params={"q": "192.0.2", "search_mode": "ip"})
    ).status_code == 422


async def test_typed_attribute_filters_and_presence(api_client, inventory):
    types, (first, _) = inventory
    a = await create_ci(
        api_client,
        types["server"],
        first,
        "a",
        attributes={
            "metric": 2,
            "environment": "prod",
            "label": "Alpha% one",
            "presence": False,
            "day": "2026-01-10",
            "moment": "2026-01-10T14:00:00+03:00",
        },
    )
    b = await create_ci(
        api_client,
        types["server"],
        first,
        "b",
        attributes={
            "metric": 8,
            "environment": "test",
            "label": "Beta",
            "presence": 0,
            "day": "2026-01-20",
            "moment": "2026-01-10T13:00:00Z",
        },
    )
    c = await create_ci(
        api_client,
        types["server"],
        first,
        "c",
        attributes={
            "metric": "8",
            "environment": "prod",
            "label": "AlphaX one",
            "presence": None,
            "day": "2026-02-30",
            "moment": "wrong",
        },
    )
    d = await create_ci(
        api_client,
        types["server"],
        first,
        "d",
        attributes={"metric": 16, "environment": "dev", "label": 100, "day": "2026-02-01"},
    )
    e = await create_ci(
        api_client,
        types["server"],
        first,
        "e",
        attributes={"metric": True, "environment": "prod", "presence": "", "day": "not a date"},
    )

    async def filtered(*filters):
        return await ids(api_client, is_id=first, attribute_filters=json.dumps(filters))

    assert await filtered(
        {"field": "metric", "op": "eq", "value": 2},
        {"field": "metric", "op": "range", "minimum": 8, "maximum": 16},
        {"field": "environment", "op": "in", "values": ["prod", "test"]},
    ) == {a, b}
    assert await filtered({"field": "metric", "op": "eq", "value": "8"}) == {c}
    assert await filtered({"field": "metric", "op": "eq", "value": True}) == {e}
    assert await filtered({"field": "metric", "op": "range", "minimum": 8}) == {b, d}
    assert await filtered({"field": "label", "op": "contains", "value": "alpha%"}) == {a}
    assert await filtered({"field": "presence", "op": "is_set"}) == {a, b, e}
    assert await filtered({"field": "presence", "op": "is_not_set"}) == {c, d}
    assert await filtered(
        {"field": "day", "op": "range", "minimum": "2026-01-10", "maximum": "2026-01-31"}
    ) == {a, b}
    assert await filtered(
        {
            "field": "moment",
            "op": "range",
            "minimum": "2026-01-10T10:00:00Z",
            "maximum": "2026-01-10T12:00:00Z",
        }
    ) == {a}


@pytest.mark.parametrize(
    "filters",
    [
        "not-json",
        '[{"field":"cpu","op":"range"}]',
        '[{"field":"cpu","op":"range","minimum":8,"maximum":4}]',
        '[{"field":"cpu","op":"range","minimum":8,"maximum":"2026-01-01"}]',
        '[{"field":"day","op":"range","minimum":"2026-02-30"}]',
        '[{"field":"name","op":"contains","value":1}]',
        '[{"field":"name","op":"in","values":[]}]',
    ],
)
async def test_invalid_attribute_filter_returns_422(api_client, filters):
    response = await api_client.get("/api/v1/cis", params={"attribute_filters": filters})
    assert response.status_code == 422 and "attribute_filters" in response.json()["detail"], (
        response.text
    )


async def test_sorting_and_page_sizes(api_client, inventory, db):
    types, (first, _) = inventory
    base = datetime(2026, 1, 1, tzinfo=UTC)
    # Разные типы, статусы и timestamp; одинаковые даты возможны при пакетных операциях.
    rows = [
        CI(
            type_id=types["server"] if i % 2 else types["storage"],
            name=f"item-{i:02d}",
            status="active" if i % 2 else "planned",
            created_by="test",
            updated_by="test",
            updated_at=base + timedelta(days=i // 2),
        )
        for i in range(55)
    ]
    db.add_all(rows)
    await db.flush()
    db.add_all(
        [
            Relation(
                type_id=MEMBER_OF_ID,
                source_id=row.id,
                target_id=first,
                created_by="test",
                updated_by="test",
            )
            for row in rows
        ]
    )
    await db.commit()
    page = await list_page(api_client, is_id=first)
    assert page["total"] == 55 and page["limit"] == 50 and len(page["items"]) == 50
    p1 = await list_page(api_client, is_id=first, limit=25)
    p2 = await list_page(api_client, is_id=first, limit=25, offset=25)
    p3 = await list_page(api_client, is_id=first, limit=25, offset=50)
    assert [item["name"] for item in p1["items"] + p2["items"] + p3["items"]] == [
        f"item-{i:02d}" for i in range(55)
    ]
    full = await list_page(
        api_client, is_id=first, limit=100, sort_by="name", sort_direction="desc"
    )
    assert [item["name"] for item in full["items"]] == [
        f"item-{i:02d}" for i in reversed(range(55))
    ]
    for field, key in [
        (
            "status",
            lambda item: ["planned", "active", "maintenance", "decommissioned"].index(
                item["status"]
            ),
        ),
        ("updated_at", lambda item: item["updated_at"]),
    ]:
        result = await list_page(
            api_client, is_id=first, limit=100, sort_by=field, sort_direction="desc"
        )
        values = [key(item) for item in result["items"]]
        assert values == sorted(values, reverse=True)
    names = {
        item["id"]: item["name"].lower()
        for item in (await api_client.get("/api/v1/ci-types")).json()
    }
    result = await list_page(api_client, is_id=first, limit=100, sort_by="type")
    values = [names[item["type_id"]] for item in result["items"]]
    assert values == sorted(values)
    assert (await api_client.get("/api/v1/cis", params={"limit": 10})).status_code == 422


async def test_deleted_ci_discovery_and_filtered_exports(api_client, inventory, monkeypatch):
    import csv
    import io

    from openpyxl import load_workbook

    monkeypatch.setattr("app.api.v1.cis._MEMBERSHIP_BATCH_SIZE", 1)
    types, (first, second) = inventory
    a = await create_ci(api_client, types["server"], first, "export-a")
    b = await create_ci(api_client, types["server"], first, "export-b")
    await create_ci(api_client, types["server"], second, "export-other")
    removed = await create_ci(api_client, types["server"], first, "export-removed")
    assert (await api_client.delete(f"/api/v1/cis/{removed}")).status_code == 204

    assert await ids(api_client, is_id=first, q="export") == {a, b}
    archive = await list_page(api_client, is_id=first, deleted="true", q="export")
    assert [item["id"] for item in archive["items"]] == [removed]
    assert archive["items"][0]["is_id"] == first
    params = {"is_id": first, "q": "export", "sort_direction": "desc"}
    response = await api_client.get("/api/v1/export/cis", params={**params, "format": "csv"})
    assert response.status_code == 200
    rows = list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert [row["id"] for row in rows] == [b, a]
    assert [row["is_id"] for row in rows] == [first, first]

    response = await api_client.get("/api/v1/export/cis", params={**params, "format": "xlsx"})
    assert response.status_code == 200
    workbook = load_workbook(io.BytesIO(response.content), read_only=True)
    rows = list(workbook.active.values)
    assert [row[0] for row in rows[1:]] == [b, a]
    assert [row[2] for row in rows[1:]] == [first, first]
    workbook.close()
