"""Шаблон создания связи (FR-25)."""

import sqlalchemy as sa

from alembic import op

revision = "ce905aed04f1"
down_revision = "48549ebffec8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("relations", sa.Column("template_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_relations_template_id_relation_templates",
        "relations",
        "relation_templates",
        ["template_id"],
        ["id"],
    )
    op.create_index("ix_relations_template_id", "relations", ["template_id"])
    op.execute("""
        CREATE FUNCTION guard_template_removal() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF EXISTS (SELECT FROM relations r WHERE r.deleted_at IS NULL AND
                (r.template_id = OLD.id OR r.attributes->'rules' @>
                 jsonb_build_array(jsonb_build_object('template_id', OLD.id)))) THEN
                RAISE EXCEPTION 'Template is referenced by a relation' USING ERRCODE = '23503';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER guard_template_removal BEFORE UPDATE OF deleted_at ON relation_templates
        FOR EACH ROW WHEN (OLD.deleted_at IS NULL AND NEW.deleted_at IS NOT NULL)
        EXECUTE FUNCTION guard_template_removal()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER guard_template_removal ON relation_templates")
    op.execute("DROP FUNCTION guard_template_removal()")
    op.drop_index("ix_relations_template_id", table_name="relations")
    op.drop_constraint(
        "fk_relations_template_id_relation_templates", "relations", type_="foreignkey"
    )
    op.drop_column("relations", "template_id")
