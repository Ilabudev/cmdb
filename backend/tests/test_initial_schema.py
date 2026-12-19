"""Интеграционные проверки схемы PostgreSQL."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import CI, CIType, Relation
from app.models.relation import MEMBER_OF_ID


async def make_ci(db, code, name, **fields):
    type_id = await db.scalar(select(CIType.id).where(CIType.code == code))
    ci = CI(type_id=type_id, name=name, created_by="test", updated_by="test", **fields)
    db.add(ci)
    await db.flush()
    return ci


async def test_itsm_key_unique_among_live_cis(db):
    vm = await make_ci(db, "vm", "vm-one", itsm_key="TEST-1")
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            await make_ci(db, "server", "server-two", itsm_key="TEST-1")
    vm.deleted_at = datetime.now(UTC)
    await db.flush()
    await make_ci(db, "server", "server-two", itsm_key="TEST-1")


async def test_one_live_membership_per_ci(db):
    vm = await make_ci(db, "vm", "test-vm")
    first = await make_ci(db, "information_system", "first")
    second = await make_ci(db, "information_system", "second")

    def membership(system):
        return Relation(
            type_id=MEMBER_OF_ID,
            source_id=vm.id,
            target_id=system.id,
            created_by="test",
            updated_by="test",
        )

    link = membership(first)
    db.add(link)
    await db.flush()
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            db.add(membership(second))
            await db.flush()
    link.deleted_at = datetime.now(UTC)
    await db.flush()
    db.add(membership(second))
    await db.flush()


@pytest.mark.parametrize("manual", [True, False])
async def test_relation_template_origin(db, manual):
    from app.models import RelationTemplate, RelationType, TemplateVersion
    from app.schemas import RelationOut
    from app.services.template_relations import apply_to_source

    vm = await make_ci(db, "vm", "origin-source")
    target = await make_ci(db, "vm", "origin-target")
    rtype = await db.scalar(select(RelationType).where(RelationType.code == "network_flow"))
    common = dict(type_id=rtype.id, target_id=target.id, created_by="test", updated_by="test")
    base_rule = {"protocol": "icmp", "description": "ping", "source": "manual"}
    if manual:
        db.add(Relation(**common, source_id=vm.id, attributes={"rules": [base_rule]}))
    templates = []
    for port in ("80", "443"):
        template = RelationTemplate(**common, name=port)
        db.add(template)
        await db.flush()
        templates.append(template)
        db.add(
            TemplateVersion(
                template_id=template.id,
                version=1,
                created_by="test",
                attributes={"rules": [{"protocol": "tcp", "port": port, "description": port}]},
            )
        )
        await db.flush()
        relation = await apply_to_source(db, template.id, 1, vm.id, "test")
    assert RelationOut.model_validate(relation).template_id == (None if manual else templates[0].id)
    assert len(relation.attributes["rules"]) == 2 + int(manual)
    assert relation.attributes["rules"][-1]["template_id"] == str(templates[1].id)
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            templates[1].deleted_at = datetime.now(UTC)
            await db.flush()
    if not manual:
        relation.attributes = {"rules": [base_rule]}
        await db.flush()
        with pytest.raises(IntegrityError):
            async with db.begin_nested():
                templates[0].deleted_at = datetime.now(UTC)
                await db.flush()
