import pytest
from fastapi.testclient import TestClient

from app.core.security import Role, User, _extract_roles
from app.main import create_app
from app.seed import CI_TYPES
from app.services.attributes import (
    AttributeValidationError,
    attribute_key,
    check_schema,
    prune_removed_attributes,
    validate_attributes,
    validate_ci_attributes,
)
from app.services.audit import diff


def test_healthz():
    assert TestClient(create_app()).get("/healthz").json() == {"status": "ok"}


def test_api_requires_token():
    assert TestClient(create_app()).get("/api/v1/ci-types").status_code == 401


def test_role_hierarchy():
    editor = User("u", {Role.EDITOR})
    assert editor.has(Role.VIEWER) and editor.has(Role.EDITOR) and not editor.has(Role.ADMIN)
    assert not User("u", {"unrelated"}).has(Role.VIEWER)


def test_extract_roles_from_nested_claim():
    claims = {"realm_access": {"roles": [Role.EDITOR, {"invalid": True}, None, "other"]}}
    assert _extract_roles(claims, "realm_access.roles") == {Role.EDITOR, "other"}
    assert _extract_roles(claims, "realm_access.missing") == set()


def test_diff_only_changed_fields():
    assert diff({"a": 1, "b": 2}, {"a": 1, "b": 3, "c": 4}) == {
        "b": {"old": 2, "new": 3},
        "c": {"old": None, "new": 4},
    }


def test_attribute_validation():
    schema = {"type": "object", "properties": {"cpu": {"type": "integer"}}, "required": ["cpu"]}
    validate_attributes(schema, {"cpu": 4})
    with pytest.raises(AttributeValidationError) as exc:
        validate_attributes(schema, {"cpu": "four"})
    assert "cpu" in exc.value.errors


@pytest.mark.parametrize(
    "code,attributes,field",
    [
        ("vm", {}, "ip"),
        ("vm", {"ip": "invalid"}, "ip"),
        ("information_system", {"code": "TEST", "kind": "business"}, "criticality"),
    ],
)
def test_core_ci_attributes_are_required(code, attributes, field):
    with pytest.raises(AttributeValidationError) as exc:
        validate_ci_attributes(code, {}, attributes)
    assert field in exc.value.errors


def test_missing_attributes_and_nested_field_errors():
    schema = {
        "type": "object",
        "required": ["name", "ip"],
        "properties": {
            "rules": {
                "type": "array",
                "items": {"type": "object", "required": ["protocol", "port"]},
            }
        },
    }
    with pytest.raises(AttributeValidationError) as exc:
        validate_attributes(schema, {"rules": [{}]})
    assert set(exc.value.errors) == {"name", "ip", "rules.0.protocol", "rules.0.port"}


def test_removed_nested_attributes_reported():
    old = {"properties": {"rules": {"items": {"properties": {"port": {}, "comment": {}}}}}}
    new = {"properties": {"rules": {"items": {"properties": {"port": {}}}}}}
    value = {"rules": [{"port": "80", "comment": "first"}, {"port": "443"}]}
    result, paths = prune_removed_attributes(old, new, value)
    assert paths == ["rules.0.comment"]
    assert result == {"rules": [{"port": "80"}, {"port": "443"}]}
    assert value["rules"][0]["comment"] == "first"


def test_key_values_use_json_equality():
    assert attribute_key({"key": {"a": 1, "b": True}}, ["key"]) == attribute_key(
        {"key": {"b": True, "a": 1.0}}, ["key"]
    )
    assert attribute_key({"key": True}, ["key"]) != attribute_key({"key": 1}, ["key"])


@pytest.mark.parametrize("code,name,icon,schema", CI_TYPES)
def test_seed_schemas_are_valid(code, name, icon, schema):
    check_schema(schema)


@pytest.mark.parametrize("ports", [["65536"], ["500-100"], ["443", "443"]])
def test_invalid_flow_ports(ports):
    from app.services.attributes import validate_network_flow

    with pytest.raises(AttributeValidationError):
        validate_network_flow({"rules": [{"protocol": "tcp", "port": port} for port in ports]})
