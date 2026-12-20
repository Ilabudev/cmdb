"""FR-1, FR-23: общая валидация атрибутов CI и связей по JSON Schema 2020-12."""

from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError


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


def validate_network_flow(attributes: dict) -> None:
    """FR-24: проверки между полями после валидации структуры правила."""
    seen = set()
    for i, rule in enumerate(attributes["rules"]):
        port = rule.get("port")
        if port is not None:
            ends = [int(value) for value in port.split("-")]
            if not 1 <= ends[0] <= ends[-1] <= 65535:
                raise AttributeValidationError({f"rules.{i}.port": "Недопустимый диапазон портов"})
        key = (rule["protocol"], port)
        if key in seen:
            raise AttributeValidationError({f"rules.{i}": "Повтор протокола и порта"})
        seen.add(key)
