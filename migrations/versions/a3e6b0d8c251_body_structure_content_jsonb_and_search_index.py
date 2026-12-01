"""body_structure: new resource - whole resource in `content` JSONB plus its search index

Revision ID: a3e6b0d8c251
Revises: f2c5a9e7b140
Create Date: 2026-12-01 00:00:00.000000

Creates the FHIR R4 BodyStructure tables (see BodyStructureModel's docstring): `body_structure`
with `content` and its search columns, the index child tables `body_structure_identifier` and
`body_structure_token` and the `body_structure_pub_seq` sequence (public ids from 850000).
BodyStructure is a new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a3e6b0d8c251"
down_revision: str | None = "f2c5a9e7b140"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("patient",)


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _bigint(name: str) -> sa.Column:
    return sa.Column(name, sa.BigInteger(), nullable=True)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _child_table(name: str, *columns: sa.Column) -> None:
    """An index child table: its own id, the parent's internal id, and the given columns."""
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "body_structure_pk",
            sa.BigInteger(),
            sa.ForeignKey("body_structure.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_body_structure_pk", name, ["body_structure_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS body_structure_pub_seq START WITH 850000 INCREMENT BY 1"
    )

    reference_columns = []
    for prefix in _REFERENCE_PREFIXES:
        reference_columns += [
            _string(f"{prefix}_reference"),
            _string(f"{prefix}_type"),
            _bigint(f"{prefix}_id"),
            _string(f"{prefix}_identifier_system"),
            _string(f"{prefix}_identifier_value"),
        ]

    op.create_table(
        "body_structure",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "body_structure_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('body_structure_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        *reference_columns,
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
    op.create_index("ix_body_structure_id", "body_structure", ["id"])
    op.create_index(
        "ix_body_structure_body_structure_id",
        "body_structure",
        ["body_structure_id"],
        unique=True,
    )
    for column in ("tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_body_structure_{column}", "body_structure", [column])
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_body_structure_{prefix}_type_id",
            "body_structure",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "body_structure_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_body_structure_identifier_value", "body_structure_identifier", ["value"]
    )

    _child_table(
        "body_structure_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_body_structure_token_param_code", "body_structure_token", ["param", "code"]
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
