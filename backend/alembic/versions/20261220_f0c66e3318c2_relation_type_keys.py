"""Настраиваемые ключевые атрибуты типов связей (FR-32)."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "f0c66e3318c2"
down_revision = "ce905aed04f1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "relation_types",
        sa.Column(
            "key_attributes",
            postgresql.JSONB(),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.execute("""
        UPDATE relation_types SET key_attributes = '["protocol", "port"]'::jsonb
        WHERE code = 'network_flow'
    """)


def downgrade() -> None:
    op.drop_column("relation_types", "key_attributes")
