import uuid

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, SoftDeleted, Timestamped

# Фиксированный ID системного типа нужен предикату частичного индекса PostgreSQL.
MEMBER_OF_ID = -1


class RelationType(Base, Timestamped):
    __tablename__ = "relation_types"

    id: Mapped[int] = mapped_column(primary_key=True)
    __table_args__ = (
        CheckConstraint(f"(id = {MEMBER_OF_ID}) = (code = 'member_of')", name="member_of_id"),
    )
    attribute_schema: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    # FR-32: для network_flow это ключи правил, для остальных — ключи атрибутов связи.
    key_attributes: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(255))  # «работает на»
    reverse_name: Mapped[str] = mapped_column(String(255))  # «хостит»
    # [{"source": "vm", "target": "hypervisor"}, ...]; пустой список — любые пары
    allowed_pairs: Mapped[list[dict]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    propagates_impact: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    is_system: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class Relation(Base, Timestamped, SoftDeleted):
    """Направленная связь: source зависит от target."""

    __tablename__ = "relations"
    __table_args__ = (
        Index(
            "uq_member_of_source_alive",
            "source_id",
            unique=True,
            postgresql_where=text(f"type_id = {MEMBER_OF_ID} AND deleted_at IS NULL"),
        ),
        CheckConstraint("source_id <> target_id", name="no_self_link"),
        # FR-32: hash-индекс ограничения сравнивает полное JSONB-значение ключа.
        ExcludeConstraint(
            ("identity_key", "="),
            name="uq_relations_alive",
            using="hash",
            where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_relations_pair_alive",
            "type_id",
            "source_id",
            "target_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    type_id: Mapped[int] = mapped_column(ForeignKey("relation_types.id"))
    template_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("relation_templates.id"), index=True
    )
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cis.id"), index=True)
    target_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cis.id"), index=True)
    attributes: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    # Производный ключ вычисляет триггер БД при вставке, изменении и восстановлении.
    identity_key: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    description: Mapped[str | None] = mapped_column(Text)
