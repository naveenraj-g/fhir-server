"""linkage: new resource - whole resource in `content` JSONB plus its search index

Revision ID: e3d6a0c8b251
Revises: d2c5f9b7a140
Create Date: 2026-12-02 00:00:00.000000

Creates the FHIR R4 Linkage tables (see LinkageModel's docstring): `linkage` with `content` and
its author columns, the index child table `linkage_item`, and the
`linkage_pub_seq` sequence (public ids from 950000). Linkage is a new resource, so there is no
old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "e3d6a0c8b251"
down_revision: str | None = "d2c5f9b7a140"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _bigint(name: str) -> sa.Column:
    return sa.Column(name, sa.BigInteger(), nullable=True)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS linkage_pub_seq START WITH 950000 INCREMENT BY 1"
    )

    op.create_table(
        "linkage",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "linkage_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('linkage_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        _string("author_reference"),
        _string("author_type"),
        _bigint("author_id"),
        _string("author_identifier_system"),
        _string("author_identifier_value"),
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
    op.create_index("ix_linkage_id", "linkage", ["id"])
    op.create_index("ix_linkage_linkage_id", "linkage", ["linkage_id"], unique=True)
    for column in ("tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_linkage_{column}", "linkage", [column])
    op.create_index(
        "ix_linkage_author_type_id", "linkage", ["author_type", "author_id"]
    )

    op.create_table(
        "linkage_item",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "linkage_pk",
            sa.BigInteger(),
            sa.ForeignKey("linkage.id"),
            nullable=False,
        ),
        _string("item_type"),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_linkage_item_linkage_pk", "linkage_item", ["linkage_pk"])
    op.create_index(
        "ix_linkage_item_type_ref",
        "linkage_item",
        ["item_type", "reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
