import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, SoftDeleted, Timestamped


class ISEditor(Base):
    __tablename__ = "is_editors"

    is_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cis.id"), primary_key=True)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    username: Mapped[str] = mapped_column(String(255), primary_key=True)


class RelationTemplate(Base, Timestamped, SoftDeleted):
    __tablename__ = "relation_templates"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    type_id: Mapped[int] = mapped_column(ForeignKey("relation_types.id"))
    target_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cis.id"))
    deprecated: Mapped[bool] = mapped_column(server_default=text("false"))


class TemplateVersion(Base):
    __tablename__ = "template_versions"
    __table_args__ = (CheckConstraint("version > 0", name="positive_version"),)

    template_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("relation_templates.id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    attributes: Mapped[dict] = mapped_column(JSONB)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
