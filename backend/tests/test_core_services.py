"""E2.2–E2.3: аудит и права на реальной PostgreSQL."""

import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.core.security import Role, User
from app.models import CI, AuditEvent, ISEditor, Relation
from app.models.relation import MEMBER_OF_ID
from app.services import audit
from app.services.permissions import require_ci_editor
from tests.test_initial_schema import make_ci


@pytest.mark.parametrize("commit", [False, True])
async def test_audit_is_atomic_with_change(db, commit):
    ci = await make_ci(db, "server", "audit-test")
    ci_id = ci.id
    import_id = uuid.uuid4()
    audit.record(
        db,
        entity="ci",
        entity_id=ci_id,
        action="create",
        actor="test",
        changes=audit.diff({}, {"name": ci.name}),
        source="import",
        import_id=import_id,
    )
    if commit:
        await db.commit()
    else:
        await db.rollback()
    saved = await db.get(CI, ci_id)
    event = await db.scalar(select(AuditEvent).where(AuditEvent.import_id == import_id))
    assert (saved is not None) == commit
    assert (event is not None) == commit
    if event is not None:
        assert event.actor == "test"
        assert event.source == "import"
        assert event.changes == {"name": {"old": None, "new": "audit-test"}}


async def test_no_audit_for_unchanged_update(db):
    ci_id = uuid.uuid4()
    audit.record(
        db,
        entity="ci",
        entity_id=ci_id,
        action="update",
        actor="test",
        changes=audit.diff({"name": "same"}, {"name": "same"}),
    )
    await db.flush()
    assert await db.scalar(select(AuditEvent).where(AuditEvent.entity_id == str(ci_id))) is None


async def test_only_editor_of_own_system_can_write(db):
    system = await make_ci(db, "information_system", "permissions-system")
    ci = await make_ci(db, "server", "permissions-server")
    db.add_all(
        [
            Relation(
                type_id=MEMBER_OF_ID,
                source_id=ci.id,
                target_id=system.id,
                created_by="test",
                updated_by="test",
            ),
            ISEditor(is_id=system.id, username="allowed", created_by="test"),
        ]
    )
    await db.flush()
    await db.refresh(ci, ["type"])
    await require_ci_editor(db, User("allowed", {Role.EDITOR}), ci)
    await require_ci_editor(db, User("admin", {Role.ADMIN}), ci)
    for user in [User("other", {Role.EDITOR}), User("allowed", {Role.VIEWER})]:
        with pytest.raises(HTTPException) as exc:
            await require_ci_editor(db, user, ci)
        assert exc.value.status_code == 403
