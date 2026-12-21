"""Ключ уникальности связи по FR-32, в том числе при восстановлении FR-4."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "96b803fdc741"
down_revision = "f0c66e3318c2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "relations",
        sa.Column(
            "identity_key",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.execute("""
        CREATE FUNCTION set_relation_identity() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            relation_code text;
            key_fields jsonb;
            key_values jsonb := '{}'::jsonb;
        BEGIN
            SELECT code, key_attributes INTO relation_code, key_fields
            FROM relation_types WHERE id = NEW.type_id;
            IF relation_code NOT IN ('member_of', 'network_flow') THEN
                IF NEW.deleted_at IS NULL AND EXISTS (
                    SELECT 1 FROM jsonb_array_elements_text(key_fields) AS k(field)
                    WHERE NOT (NEW.attributes ? k.field)
                       OR NEW.attributes -> k.field = 'null'::jsonb
                ) THEN
                    RAISE EXCEPTION 'Relation key attribute is missing'
                        USING ERRCODE = '23514', CONSTRAINT = 'relation_key_attributes_required';
                END IF;
                SELECT COALESCE(jsonb_object_agg(k.field, NEW.attributes -> k.field), '{}'::jsonb)
                INTO key_values FROM jsonb_array_elements_text(key_fields) AS k(field);
            END IF;
            NEW.identity_key := jsonb_build_array(
                NEW.type_id, NEW.source_id::text, NEW.target_id::text, key_values
            );
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER set_relation_identity BEFORE INSERT OR UPDATE OF
            type_id, source_id, target_id, attributes, deleted_at, identity_key ON relations
        FOR EACH ROW EXECUTE FUNCTION set_relation_identity()
    """)
    op.execute("UPDATE relations SET identity_key = identity_key")
    op.drop_index("uq_relations_alive", table_name="relations")
    op.execute("""
        ALTER TABLE relations ADD CONSTRAINT uq_relations_alive
        EXCLUDE USING hash (identity_key WITH =) WHERE (deleted_at IS NULL)
    """)
    op.create_index(
        "ix_relations_pair_alive",
        "relations",
        ["type_id", "source_id", "target_id"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.execute("""
        CREATE FUNCTION refresh_relation_identities() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.code NOT IN ('member_of', 'network_flow') THEN
                UPDATE relations SET identity_key = identity_key WHERE type_id = NEW.id;
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER refresh_relation_identities AFTER UPDATE OF key_attributes ON relation_types
        FOR EACH ROW WHEN (OLD.key_attributes IS DISTINCT FROM NEW.key_attributes)
        EXECUTE FUNCTION refresh_relation_identities()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER refresh_relation_identities ON relation_types")
    op.execute("DROP FUNCTION refresh_relation_identities()")
    op.execute("ALTER TABLE relations DROP CONSTRAINT uq_relations_alive")
    op.drop_index("ix_relations_pair_alive", table_name="relations")
    op.create_index(
        "uq_relations_alive",
        "relations",
        ["type_id", "source_id", "target_id"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.execute("DROP TRIGGER set_relation_identity ON relations")
    op.execute("DROP FUNCTION set_relation_identity()")
    op.drop_column("relations", "identity_key")
