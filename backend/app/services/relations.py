"""Общие проверки связей и блокировка концов при изменении графа."""

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import CI, CIType, Relation, RelationType
from app.services.attributes import attribute_key


async def lock_endpoints(session: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, CI]:
    # FR-19, FR-4: обычные CI блокируются раньше ИС, затем в порядке UUID.
    stmt = (
        select(CI)
        .join(CIType, CIType.id == CI.type_id)
        .where(CI.id.in_(list(ids)))
        .order_by(CIType.code == "information_system", CI.id)
        .with_for_update(of=CI)
        .execution_options(populate_existing=True)
    )
    return {ci.id: ci for ci in await session.scalars(stmt)}


def relation_pair_allowed(rtype: RelationType, source: CI, target: CI) -> bool:
    if source.id == target.id:
        return False
    if rtype.code == "member_of":
        return source.type.code != "information_system" and target.type.code == "information_system"
    if rtype.code == "network_flow":
        return source.type.code == target.type.code == "vm"
    pair = {"source": source.type.code, "target": target.type.code}
    return not rtype.allowed_pairs or pair in rtype.allowed_pairs


def relation_identity(relation: Relation, rtype: RelationType) -> tuple:
    keys = [] if rtype.code in {"member_of", "network_flow"} else rtype.key_attributes
    return (
        relation.type_id,
        relation.source_id,
        relation.target_id,
        attribute_key(relation.attributes, keys),
    )
