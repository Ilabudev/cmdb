"""FR-2, FR-29: типизированные фильтры и режимы поиска CI в PostgreSQL."""

from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from ipaddress import ip_address

from fastapi import HTTPException, status
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import Date, DateTime, Numeric, and_, case, cast, func, or_
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.sql.elements import ColumnElement

from app.models import CI, CIType
from app.schemas import (
    AttributeContains,
    AttributeEquals,
    AttributeIn,
    AttributePresence,
    AttributeRange,
    AttributeValue,
    CIAttributeFilter,
    CISearchMode,
)

_attribute_filters = TypeAdapter(list[CIAttributeFilter])


def _contains(expression: ColumnElement, value: str) -> ColumnElement[bool]:
    escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return expression.ilike(f"%{escaped}%", escape="\\")


def _dns_name(value: str) -> ColumnElement[bool]:
    return func.lower(func.rtrim(CI.name, ".")) == value.removesuffix(".").lower()


def exact_name(value: str) -> ColumnElement[bool]:
    return or_(
        and_(CIType.code == "vm", _dns_name(value)), and_(CIType.code != "vm", CI.name == value)
    )


def exact_ip(value: str) -> ColumnElement[bool]:
    try:
        address = ip_address(value)
        if getattr(address, "scope_id", None) is not None:
            raise ValueError("IPv6 scope is not part of an IP address")
    except ValueError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, {"ip": "Укажите IPv4 или IPv6 адрес"}
        ) from exc
    attribute = CI.attributes["ip"]
    text_value = attribute.astext
    # Сравниваем адреса, включая разные записи одного IPv6, и не приводим мусорные значения.
    parsed = case(
        (
            and_(
                func.jsonb_typeof(attribute) == "string",
                func.pg_input_is_valid(text_value, "inet"),
                ~text_value.contains("/"),
            ),
            cast(text_value, INET),
        )
    )
    return parsed == address


def search_condition(value: str, mode: CISearchMode) -> ColumnElement[bool]:
    if mode == "dns_name":
        return and_(CIType.code == "vm", _dns_name(value))
    if mode == "ip":
        return exact_ip(value)
    if mode == "itsm_key":
        return CI.itsm_key == value
    return or_(_contains(CI.name, value), _contains(CI.description, value))


def _equals(field: str, value: AttributeValue) -> ColumnElement[bool]:
    if isinstance(value, bool):
        kind = "boolean"
    elif isinstance(value, int | float):
        kind = "number"
    else:
        kind = "string"
    # JSONB containment использует имеющийся GIN; проверяем и тип скалярного поля.
    return and_(
        CI.attributes.contains({field: value}), func.jsonb_typeof(CI.attributes[field]) == kind
    )


def _bound(value: int | float | str | None) -> Decimal | date | datetime | None:
    if value is None:
        return None
    if isinstance(value, int | float):
        return Decimal(str(value))
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value:
            return parsed
    except ValueError:
        pass
    try:
        parsed_datetime = datetime.fromisoformat(value)
        if "T" in value and parsed_datetime.tzinfo is not None:
            return parsed_datetime
    except ValueError:
        pass
    raise ValueError("Границы должны быть числами, ISO-датами или timestamp с часовым поясом")


def _range_condition(item: AttributeRange) -> ColumnElement[bool]:
    lower, upper = _bound(item.minimum), _bound(item.maximum)
    if lower is None and upper is None:
        raise ValueError("Укажите хотя бы одну границу диапазона")
    if (
        lower is not None
        and upper is not None
        and (type(lower) is not type(upper) or lower > upper)
    ):
        raise ValueError("Границы диапазона должны иметь одинаковый тип и правильный порядок")
    sample = lower if lower is not None else upper
    attribute = CI.attributes[item.field]
    text_value = attribute.astext
    if isinstance(sample, Decimal):
        expression = case((func.jsonb_typeof(attribute) == "number", cast(text_value, Numeric)))
    elif isinstance(sample, datetime):
        valid = and_(
            func.jsonb_typeof(attribute) == "string",
            text_value.op("~")(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T.*(Z|[+-][0-9]{2}:[0-9]{2})$"),
            func.pg_input_is_valid(text_value, "timestamp with time zone"),
        )
        expression = case((valid, cast(text_value, DateTime(timezone=True))))
    else:
        valid = and_(
            func.jsonb_typeof(attribute) == "string",
            text_value.op("~")(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"),
            func.pg_input_is_valid(text_value, "date"),
        )
        expression = case((valid, cast(text_value, Date)))
    conditions = []
    if lower is not None:
        conditions.append(expression >= lower)
    if upper is not None:
        conditions.append(expression <= upper)
    return and_(*conditions)


def _attribute_condition(item: CIAttributeFilter) -> ColumnElement[bool]:
    if isinstance(item, AttributeEquals):
        return _equals(item.field, item.value)
    if isinstance(item, AttributeIn):
        return or_(*[_equals(item.field, value) for value in item.values])
    if isinstance(item, AttributeRange):
        return _range_condition(item)
    attribute = CI.attributes[item.field]
    if isinstance(item, AttributeContains):
        return and_(
            func.jsonb_typeof(attribute) == "string", _contains(attribute.astext, item.value)
        )
    if isinstance(item, AttributePresence):
        present = and_(CI.attributes.has_key(item.field), func.jsonb_typeof(attribute) != "null")
        return present if item.op == "is_set" else ~present
    raise ValueError("Неизвестная операция фильтрации")


def attribute_conditions(value: str | None) -> list[ColumnElement[bool]]:
    if value is None:
        return []
    try:
        filters = _attribute_filters.validate_json(value)
    except ValidationError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {"attribute_filters": exc.errors(include_context=False, include_input=False)},
        ) from exc
    grouped = defaultdict(list)
    for item in filters:
        try:
            grouped[item.field].append(_attribute_condition(item))
        except ValueError as exc:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, {"attribute_filters": {item.field: str(exc)}}
            ) from exc
    return [or_(*conditions) for conditions in grouped.values()]
