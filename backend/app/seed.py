"""Встроенные типы CI и связей. Идемпотентно: `python -m app.seed`."""

import asyncio

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import CI, CIType, RelationType
from app.models.relation import MEMBER_OF_ID
from app.services import audit


def _obj(required: list[str] | None = None, **props: dict) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


_STR = {"type": "string"}
_INT = {"type": "integer", "minimum": 0}
_NUM = {"type": "number", "minimum": 0}
_IP = {"type": "string", "format": "ipv4"}

FLOW_RULE = _obj(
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
FLOW_SCHEMA = _obj(["rules"], rules={"type": "array", "minItems": 1, "items": FLOW_RULE})

CI_TYPES = [
    (
        "information_system",
        "Информационная система",
        "system",
        _obj(
            ["code", "kind", "criticality"],
            code={"type": "string", "minLength": 1},
            kind={"enum": ["business", "infrastructure"]},
            criticality={
                "enum": ["mission_critical", "business_critical", "business_operational", "office"]
            },
            business_owner=_STR,
            support_group=_STR,
            sla=_STR,
            personal_data={"type": "boolean"},
        ),
    ),
    (
        "server",
        "Физический сервер",
        "server",
        _obj(vendor=_STR, model=_STR, serial=_STR, cpu=_INT, ram_gb=_INT, location=_STR, rack=_STR),
    ),
    (
        "hypervisor",
        "Гипервизор/кластер",
        "cluster",
        _obj(platform={"enum": ["vmware", "kvm", "hyper-v", "proxmox", "other"]}, version=_STR),
    ),
    (
        "vm",
        "Виртуальная машина",
        "vm",
        _obj(
            ["ip"],
            cpu=_INT,
            ram_gb=_INT,
            disk_gb=_INT,
            os=_STR,
            environment={"enum": ["prod", "test", "dev"]},
            ip={"type": "string", "anyOf": [{"format": "ipv4"}, {"format": "ipv6"}]},
        ),
    ),
    (
        "network_device",
        "Сетевое устройство",
        "router",
        _obj(
            kind={"enum": ["switch", "router", "firewall", "load_balancer", "other"]},
            vendor=_STR,
            model=_STR,
            mgmt_ip=_IP,
        ),
    ),
    (
        "network",
        "Сеть/подсеть",
        "network",
        _obj(
            ["cidr"],
            cidr=_STR,
            vlan={"type": "integer", "minimum": 1, "maximum": 4094},
            gateway=_IP,
        ),
    ),
    ("os", "Операционная система", "os", _obj(family=_STR, version=_STR)),
    ("software", "ПО/приложение", "app", _obj(vendor=_STR, version=_STR)),
    (
        "database",
        "СУБД/база",
        "database",
        _obj(engine=_STR, version=_STR, port={"type": "integer", "minimum": 1, "maximum": 65535}),
    ),
    ("storage", "СХД", "storage", _obj(vendor=_STR, model=_STR, capacity_tb=_NUM)),
]

RELATION_TYPES = [
    ("network_flow", "обращается к", "принимает обращения от"),
    ("runs_on", "работает на", "хостит"),
    ("installed_on", "установлено на", "содержит"),
    ("depends_on", "зависит от", "нужен для"),
    ("connected_to", "подключено к", "подключено"),
    ("member_of", "входит в", "включает"),
    ("uses_storage", "использует СХД", "предоставляет хранилище"),
]


async def seed() -> None:
    async with SessionLocal() as session:
        authors = {"created_by": "system", "updated_by": "system"}

        async def insert(obj, entity, fields):
            session.add(obj)
            await session.flush()
            audit.record(
                session,
                entity=entity,
                entity_id=obj.id,
                action="create",
                actor="system",
                changes=audit.diff({}, fields),
            )

        existing = {t.code: t for t in await session.scalars(select(CIType))}
        for code, name, icon, schema in CI_TYPES:
            if code not in existing:
                fields = dict(
                    code=code, name=name, icon=icon, attribute_schema=schema, is_system=True
                )
                existing[code] = CIType(**fields, **authors)
                await insert(existing[code], "ci_type", fields)

        have_rel = set(await session.scalars(select(RelationType.code)))
        for code, name, reverse in RELATION_TYPES:
            if code in have_rel:
                continue
            fields = dict(code=code, name=name, reverse_name=reverse, is_system=True)
            if code == "member_of":
                fields.update(
                    id=MEMBER_OF_ID, allowed_pairs=[{"source": "*", "target": "information_system"}]
                )
            elif code == "network_flow":
                fields.update(
                    allowed_pairs=[{"source": "vm", "target": "vm"}], attribute_schema=FLOW_SCHEMA
                )
            await insert(RelationType(**fields, **authors), "relation_type", fields)

        system_type = existing["information_system"]
        infra = await session.scalar(
            select(CI.id).where(
                CI.type_id == system_type.id,
                CI.deleted_at.is_(None),
                CI.attributes["code"].astext == "INFRA",
            )
        )
        if infra is None:
            fields = dict(
                type_id=system_type.id,
                name="Инфраструктура",
                attributes={
                    "code": "INFRA",
                    "kind": "infrastructure",
                    "criticality": "business_operational",
                },
            )
            await insert(CI(**fields, **authors), "ci", fields)
        await session.commit()


if __name__ == "__main__":
    asyncio.run(seed())
