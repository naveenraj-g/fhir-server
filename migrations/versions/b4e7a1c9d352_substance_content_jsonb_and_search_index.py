"""substance: new resource - whole resource in `content` JSONB plus its search index

Revision ID: b4e7a1c9d352
Revises: a3d6f9b2c814
Create Date: 2026-11-29 00:00:00.000000

Creates the FHIR R4 Substance tables (see SubstanceModel's docstring): `substance` with
`content` and the `status` column, the index child tables `substance_identifier`,
`substance_container_identifier`, `substance_token`, `substance_instance` and
`substance_reference`, the `substance_status` enum and the `substance_pub_seq` sequence (public
ids from 640000). Substance is a new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b4e7a1c9d352"
down_revision: str | None = "a3d6f9b2c814"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = ("active", "inactive", "entered-in-error")
_IDENTIFIER_COLUMNS = (
    "system",
    "value",
    "type_system",
    "type_code",
    "type_text_norm",
    "type_display_norm",
)


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _child_table(name: str, *columns: sa.Column) -> None:
    """An index child table: its own id, the parent's internal id, and the given columns."""
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "substance_pk",
            sa.BigInteger(),
            sa.ForeignKey("substance.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_substance_pk", name, ["substance_pk"])


def upgrade() -> None:
    postgresql.ENUM(*_STATUS, name="substance_status").create(
        op.get_bind(), checkfirst=True
    )
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS substance_pub_seq START WITH 640000 INCREMENT BY 1"
    )

    op.create_table(
        "substance",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "substance_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('substance_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="substance_status", create_type=False),
            nullable=True,
        ),
        _string("tenant_id", nullable=False),
        _string("created_by", nullable=False),
        _string("updated_by"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
        _timestamp("updated_at"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_substance_id", "substance", ["id"])
    op.create_index(
        "ix_substance_substance_id", "substance", ["substance_id"], unique=True
    )
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_substance_{column}", "substance", [column])

    for table in ("substance_identifier", "substance_container_identifier"):
        _child_table(table, *(_string(name) for name in _IDENTIFIER_COLUMNS))
        op.create_index(f"ix_{table}_value", table, ["value"])

    _child_table(
        "substance_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_substance_token_param_code", "substance_token", ["param", "code"]
    )

    _child_table(
        "substance_instance",
        _timestamp("expiry_start"),
        _timestamp("expiry_end"),
        sa.Column("quantity_value", sa.Numeric(), nullable=True),
        _string("quantity_system"),
        _string("quantity_code"),
        _string("quantity_unit"),
    )
    op.create_index(
        "ix_substance_instance_expiry",
        "substance_instance",
        ["expiry_start", "expiry_end"],
    )
    op.create_index(
        "ix_substance_instance_quantity_value",
        "substance_instance",
        ["quantity_value"],
    )

    _child_table(
        "substance_reference",
        _string("reference_reference"),
        _string("reference_type"),
        sa.Column("reference_id", sa.BigInteger(), nullable=True),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_substance_reference_type_id",
        "substance_reference",
        ["reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
