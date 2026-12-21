"""FR-1, FR-23: общая валидация атрибутов CI и связей по JSON Schema 2020-12."""

from decimal import Decimal

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError


def object_schema(required: list[str] | None = None, **props: dict) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


IS_CORE_SCHEMA = object_schema(
    ["code", "kind", "criticality"],
    code={"type": "string", "minLength": 1},
    kind={"enum": ["business", "infrastructure"]},
    criticality={
        "enum": ["mission_critical", "business_critical", "business_operational", "office"]
    },
)
VM_CORE_SCHEMA = object_schema(
    ["ip"], ip={"type": "string", "anyOf": [{"format": "ipv4"}, {"format": "ipv6"}]}
)
_CI_CORE_SCHEMAS = {"information_system": IS_CORE_SCHEMA, "vm": VM_CORE_SCHEMA}


FLOW_RULE = object_schema(
    ["protocol", "description", "source"],
    protocol={"enum": ["tcp", "udp", "icmp", "any"]},
    port={"type": "string", "pattern": "^[1-9][0-9]{0,4}(-[1-9][0-9]{0,4})?$"},
    description={"type": "string", "minLength": 1},
    source={"type": "string", "pattern": "^(manual|import|template|api:.+)$"},
    template_id={"type": "string", "format": "uuid"},
    template_version={"type": "integer", "minimum": 1},
)
FLOW_RULE["allOf"] = [
    {
        "if": {"properties": {"protocol": {"enum": ["tcp", "udp"]}}},
        "then": {"required": ["port"]},
        "else": {"not": {"required": ["port"]}},
    },
    {
        "if": {"properties": {"source": {"const": "template"}}},
        "then": {"required": ["template_id", "template_version"]},
        "else": {"properties": {"template_id": False, "template_version": False}},
    },
]
FLOW_SCHEMA = object_schema(["rules"], rules={"type": "array", "minItems": 1, "items": FLOW_RULE})


class AttributeValidationError(ValueError):
    def __init__(self, errors: dict[str, str]):
        super().__init__("Invalid attributes")
        self.errors = errors


def check_schema(schema: dict) -> None:
    """Проверяет, что схема типа сама по себе корректна."""
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise AttributeValidationError({"attribute_schema": exc.message}) from exc


def validate_attributes(schema: dict, attributes: dict) -> None:
    errors: dict[str, str] = {}
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    for error in validator.iter_errors(attributes):
        path = list(map(str, error.absolute_path))
        if error.validator == "required":
            for field in error.validator_value:
                if field not in error.instance:
                    errors[".".join([*path, field])] = "Обязательное поле"
        else:
            errors.setdefault(".".join(path) or "$", error.message)
    if errors:
        raise AttributeValidationError(errors)


def validate_ci_attributes(code: str, schema: dict, attributes: dict) -> None:
    validate_attributes(schema, attributes)
    # FR-20 и временное решение FR-12: обязательные реквизиты ИС и IP ВМ сохраняются.
    if code in _CI_CORE_SCHEMAS:
        validate_attributes(_CI_CORE_SCHEMAS[code], attributes)


def _prune_removed(
    old_schema: object, new_schema: object, value: object, path: str = ""
) -> tuple[object, list[str]]:
    old_schema = old_schema if isinstance(old_schema, dict) else {}
    new_schema = new_schema if isinstance(new_schema, dict) else {}
    removed = []
    if isinstance(value, dict):
        old = old_schema.get("properties", {})
        new = new_schema.get("properties", {})
        result = value.copy()
        for field in old.keys() & value.keys():
            field_path = f"{path}.{field}" if path else field
            if field not in new:
                removed.append(field_path)
                del result[field]
            else:
                result[field], paths = _prune_removed(
                    old[field], new[field], value[field], field_path
                )
                removed.extend(paths)
        return result, removed
    if isinstance(value, list):
        result = []
        for index, item in enumerate(value):
            item_path = f"{path}.{index}" if path else str(index)
            new_item, paths = _prune_removed(
                old_schema.get("items", {}), new_schema.get("items", {}), item, item_path
            )
            result.append(new_item)
            removed.extend(paths)
        return result, removed
    return value, removed


def prune_removed_attributes(
    old_schema: dict, new_schema: dict, attributes: dict
) -> tuple[dict, list[str]]:
    """FR-6: создаёт копию атрибутов без удалённых из схемы свойств и список путей."""
    result, removed = _prune_removed(old_schema, new_schema, attributes)
    return result, sorted(removed)


def _json_key(value: object) -> tuple:
    """Сравнение JSON-значений с семантикой JSONB, включая порядок ключей и числа."""
    if isinstance(value, bool):
        return ("boolean", value)
    if isinstance(value, int | float):
        return ("number", Decimal(str(value)))
    if isinstance(value, dict):
        return ("object", tuple((key, _json_key(item)) for key, item in sorted(value.items())))
    if isinstance(value, list):
        return ("array", tuple(_json_key(item) for item in value))
    return ("string", value) if value is not None else ("null",)


def json_values_equal(left: object, right: object) -> bool:
    return _json_key(left) == _json_key(right)


def attribute_key(attributes: dict, fields: list[str], *, network_rule: bool = False) -> tuple:
    """FR-32: выбранные поля обязательны; у icmp/any нет порта."""
    values = []
    for field in fields:
        value = attributes.get(field)
        if value is None and not (
            network_rule and field == "port" and attributes.get("protocol") in {"icmp", "any"}
        ):
            raise AttributeValidationError({field: "Обязательный ключевой атрибут"})
        values.append(_json_key(value))
    return tuple(values)


def validate_network_flow(attributes: dict, key_attributes: list[str] | None = None) -> None:
    """FR-24: проверки между полями после валидации структуры правила."""
    seen = set()
    for i, rule in enumerate(attributes["rules"]):
        port = rule.get("port")
        if port is not None:
            ends = [int(value) for value in port.split("-")]
            if not 1 <= ends[0] <= ends[-1] <= 65535:
                raise AttributeValidationError({f"rules.{i}.port": "Недопустимый диапазон портов"})
        try:
            key = attribute_key(
                rule,
                ["protocol", "port"] if key_attributes is None else key_attributes,
                network_rule=True,
            )
        except AttributeValidationError as exc:
            errors = {f"rules.{i}.{field}": message for field, message in exc.errors.items()}
            raise AttributeValidationError(errors) from exc
        if key in seen:
            raise AttributeValidationError({f"rules.{i}": "Повтор ключевых атрибутов правила"})
        seen.add(key)


def validate_relation_attributes(
    code: str, schema: dict, keys: list[str], attributes: dict
) -> None:
    validate_attributes(schema, attributes)
    if code == "network_flow":
        # FR-24: базовые правила обязательны независимо от расширения схемы типа.
        validate_attributes(FLOW_SCHEMA, attributes)
        validate_network_flow(attributes, keys)
    else:
        attribute_key(attributes, keys)
