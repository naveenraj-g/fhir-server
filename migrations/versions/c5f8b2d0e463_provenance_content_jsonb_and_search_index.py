"""provenance: new resource - whole resource in `content` JSONB plus its search index

Revision ID: c5f8b2d0e463
Revises: b4e7a1c9d352
Create Date: 2026-11-29 00:00:00.000000

Creates the FHIR R4 Provenance tables (see ProvenanceModel's docstring): `provenance` with
`content`, the `recorded` / `occurred` / `location` columns, the index child tables
`provenance_token` and `provenance_reference`, and the `provenance_pub_seq` sequence (public ids
from 270000, the block reserved for Provenance). No enum: no search parameter reads a
required-binding code.

Provenance is a new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c5f8b2d0e463"
down_revision: str | None = "b4e7a1c9d352"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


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
            "provenance_pk",
            sa.BigInteger(),
            sa.ForeignKey("provenance.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_provenance_pk", name, ["provenance_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS provenance_pub_seq START WITH 270000 INCREMENT BY 1"
    )

    op.create_table(
        "provenance",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "provenance_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('provenance_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        _timestamp("recorded"),
        _timestamp("occurred_start"),
        _timestamp("occurred_end"),
        _string("location_reference"),
        _string("location_type"),
        sa.Column("location_id", sa.BigInteger(), nullable=True),
        _string("location_identifier_system"),
        _string("location_identifier_value"),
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
    op.create_index("ix_provenance_id", "provenance", ["id"])
    op.create_index(
        "ix_provenance_provenance_id", "provenance", ["provenance_id"], unique=True
    )
    for column in ("recorded", "location_id", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_provenance_{column}", "provenance", [column])
    op.create_index(
        "ix_provenance_occurred", "provenance", ["occurred_start", "occurred_end"]
    )

    _child_table(
        "provenance_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_provenance_token_param_code", "provenance_token", ["param", "code"]
    )

    _child_table(
        "provenance_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        sa.Column("reference_id", sa.BigInteger(), nullable=True),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_provenance_reference_param_type_id",
        "provenance_reference",
        ["param", "reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
