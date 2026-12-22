import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.models.ci import CIStatus


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


# --- CI types ---


class CITypeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    icon: str | None = Field(default=None, max_length=64)
    attribute_schema: dict = Field(default_factory=lambda: {"type": "object", "properties": {}})


class CITypeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    icon: str | None = Field(default=None, max_length=64)
    attribute_schema: dict | None = None


class CITypeOut(ORM):
    id: int
    code: str
    name: str
    description: str | None
    icon: str | None
    attribute_schema: dict
    is_system: bool


class TypeChangeConflict(BaseModel):
    id: str
    name: str | None = None
    fields: dict[str, str]


class TypeChangeRemovedValue(BaseModel):
    field: str
    value: Any


class TypeChangeRemoval(BaseModel):
    id: str
    name: str | None = None
    fields: list[str]
    values: list[TypeChangeRemovedValue] = Field(default_factory=list)


class TypeChangeReport(BaseModel):
    compatible: bool = Field(description="Данные совместимы после предложенного удаления значений")
    conflicts: list[TypeChangeConflict] = Field(default_factory=list)
    removals: list[TypeChangeRemoval] = Field(default_factory=list)
    affected_count: int = Field(default=0, description="Количество записей с удаляемыми значениями")
    confirmation_token: str | None = Field(
        default=None, description="Подтверждает актуальный состав удаляемых значений"
    )


# --- CI ---


class CIIn(BaseModel):
    type_id: int
    is_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=255)
    status: CIStatus = CIStatus.ACTIVE
    itsm_key: str | None = Field(default=None, min_length=1, max_length=255)
    owner: str | None = None
    description: str | None = None
    tags: list[str] = []
    attributes: dict = {}


class CIUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    updated_at: AwareDatetime = Field(description="Timestamp CI из ранее полученной записи")
    name: str | None = Field(default=None, min_length=1, max_length=255)
    status: CIStatus | None = None
    itsm_key: str | None = Field(default=None, min_length=1, max_length=255)
    owner: str | None = None
    description: str | None = None
    tags: list[str] | None = None
    attributes: dict | None = None


class CIOut(ORM):
    id: uuid.UUID
    type_id: int
    is_id: uuid.UUID | None = None
    name: str
    status: CIStatus
    itsm_key: str | None
    owner: str | None
    description: str | None
    tags: list[str]
    attributes: dict
    created_at: datetime
    created_by: str
    updated_at: datetime
    updated_by: str


ISKind = Literal["business", "infrastructure"]
ISCriticality = Literal["mission_critical", "business_critical", "business_operational", "office"]
ISSortField = Literal["code", "name", "kind", "criticality", "ci_count", "status"]


class InformationSystemOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    kind: ISKind
    criticality: ISCriticality
    status: CIStatus
    ci_count: int


class InformationSystemPage(Page[InformationSystemOut]):
    registry_total: int


CISearchMode = Literal["name_description", "dns_name", "ip", "itsm_key"]
CISortField = Literal["name", "type", "status", "updated_at"]
SortDirection = Literal["asc", "desc"]
AttributeValue = str | int | float | bool


class AttributeFilterBase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    field: str = Field(min_length=1)


class AttributeEquals(AttributeFilterBase):
    op: Literal["eq"]
    value: AttributeValue


class AttributeContains(AttributeFilterBase):
    op: Literal["contains"]
    value: str = Field(min_length=1)


class AttributeIn(AttributeFilterBase):
    op: Literal["in"]
    values: list[AttributeValue] = Field(min_length=1)


class AttributeRange(AttributeFilterBase):
    op: Literal["range"]
    minimum: int | float | str | None = None
    maximum: int | float | str | None = None


class AttributePresence(AttributeFilterBase):
    op: Literal["is_set", "is_not_set"]


CIAttributeFilter = Annotated[
    AttributeEquals | AttributeContains | AttributeIn | AttributeRange | AttributePresence,
    Field(discriminator="op"),
]


class DeletedCIOut(CIOut):
    deleted_at: datetime


class RestoreRelationSkip(BaseModel):
    relation_id: uuid.UUID
    reason: Literal["endpoint_deleted", "invalid_relation", "duplicate", "membership_conflict"]
    message: str
    duplicate_relation_id: uuid.UUID | None = None
    related_ci_id: uuid.UUID | None = None
    fields: dict[str, str] = Field(default_factory=dict)


class CIRestoreOut(BaseModel):
    ci: CIOut
    restored_relation_ids: list[uuid.UUID]
    skipped_relations: list[RestoreRelationSkip]


class ISEditorIn(BaseModel):
    username: str = Field(min_length=1, max_length=255)


class ISEditorOut(ORM):
    username: str
    created_at: datetime
    created_by: str


# --- Relations ---


class RelationTypeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(pattern=r"^[a-z][a-z0-9_]{1,63}$")
    name: str = Field(min_length=1, max_length=255)
    reverse_name: str = Field(min_length=1, max_length=255)
    allowed_pairs: list[dict[str, str]] = Field(default_factory=list)
    attribute_schema: dict = Field(default_factory=dict)
    key_attributes: list[str] = Field(default_factory=list)
    propagates_impact: bool = True


class RelationTypeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=255)
    reverse_name: str | None = Field(default=None, min_length=1, max_length=255)
    allowed_pairs: list[dict[str, str]] | None = None
    attribute_schema: dict | None = None
    key_attributes: list[str] | None = None
    propagates_impact: bool | None = None


class RelationTypeOut(ORM):
    id: int
    code: str
    name: str
    reverse_name: str
    allowed_pairs: list[dict[str, str]]
    attribute_schema: dict
    key_attributes: list[str]
    propagates_impact: bool
    is_system: bool


class RelationIn(BaseModel):
    attributes: dict = Field(default_factory=dict)
    type_id: int
    source_id: uuid.UUID
    target_id: uuid.UUID
    description: str | None = None


class RelationOut(ORM):
    template_id: uuid.UUID | None
    attributes: dict
    id: uuid.UUID
    type_id: int
    source_id: uuid.UUID
    target_id: uuid.UUID
    description: str | None


# --- Graph ---

Direction = Literal["upstream", "downstream", "both"]


class GraphNode(BaseModel):
    id: uuid.UUID
    name: str
    type_code: str
    status: CIStatus
    depth: int


class GraphEdge(BaseModel):
    id: uuid.UUID
    type_code: str
    source_id: uuid.UUID
    target_id: uuid.UUID


class Graph(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]


# --- Audit ---


class AuditEventOut(ORM):
    id: int
    entity: str
    entity_id: str
    action: str
    changes: dict
    actor: str
    source: str
    import_id: uuid.UUID | None
    at: datetime
