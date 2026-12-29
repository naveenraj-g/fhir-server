"""device_definition: new resource - whole resource in `content` JSONB plus its search index

Revision ID: b9d3f6a1c428
Revises: a8c2e5f1d397
Create Date: 2026-12-29 00:00:00.000000

Creates the FHIR R4 DeviceDefinition tables (see DeviceDefinitionModel's docstring):
`device_definition` with `content` and its search columns (`parentDevice` as `parent_*`), the
index child tables `device_definition_identifier` and `device_definition_type`, and the
`device_definition_pub_seq` sequence (public ids from 970000). DeviceDefinition is a new
resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b9d3f6a1c428"
down_revision: str | None = "a8c2e5f1d397"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _child_table(name: str, *columns: sa.Column) -> None:
    """An index child table: its own id, the parent's internal id, and the given columns."""
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "device_definition_pk",
            sa.BigInteger(),
            sa.ForeignKey("device_definition.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_device_definition_pk", name, ["device_definition_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS device_definition_pub_seq "
        "START WITH 970000 INCREMENT BY 1"
    )

    op.create_table(
        "device_definition",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "device_definition_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('device_definition_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        _string("parent_reference"),
        _string("parent_type"),
        sa.Column("parent_id", sa.BigInteger(), nullable=True),
        _string("parent_identifier_system"),
        _string("parent_identifier_value"),
        _string("tenant_id", nullable=False),
        _string("created_by", nullable=False),
        _string("updated_by"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_device_definition_id", "device_definition", ["id"])
    op.create_index(
        "ix_device_definition_device_definition_id",
        "device_definition",
        ["device_definition_id"],
        unique=True,
    )
    for column in ("tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_device_definition_{column}", "device_definition", [column])
    op.create_index(
        "ix_device_definition_parent_type_id",
        "device_definition",
        ["parent_type", "parent_id"],
    )

    _child_table(
        "device_definition_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_device_definition_identifier_value",
        "device_definition_identifier",
        ["value"],
    )

    _child_table(
        "device_definition_type",
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_device_definition_type_code", "device_definition_type", ["code"]
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
