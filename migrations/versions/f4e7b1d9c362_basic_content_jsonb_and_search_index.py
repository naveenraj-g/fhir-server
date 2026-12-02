"""basic: new resource - whole resource in `content` JSONB plus its search index

Revision ID: f4e7b1d9c362
Revises: e3d6a0c8b251
Create Date: 2026-12-02 00:00:00.000000

Creates the FHIR R4 Basic tables (see BasicModel's docstring): `basic` with `content`, its
`created` range and its subject / author columns, the index child tables `basic_identifier` and
`basic_code`, and the `basic_pub_seq` sequence (public ids from 960000). Basic is a new
resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f4e7b1d9c362"
down_revision: str | None = "e3d6a0c8b251"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _bigint(name: str) -> sa.Column:
    return sa.Column(name, sa.BigInteger(), nullable=True)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _parent() -> sa.Column:
    return sa.Column(
        "basic_pk", sa.BigInteger(), sa.ForeignKey("basic.id"), nullable=False
    )


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS basic_pub_seq START WITH 960000 INCREMENT BY 1"
    )

    op.create_table(
        "basic",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "basic_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('basic_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        _timestamp("created_start"),
        _timestamp("created_end"),
        _string("subject_reference"),
        _string("subject_type"),
        _bigint("subject_id"),
        _string("subject_identifier_system"),
        _string("subject_identifier_value"),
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
    op.create_index("ix_basic_id", "basic", ["id"])
    op.create_index("ix_basic_basic_id", "basic", ["basic_id"], unique=True)
    for column in ("tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_basic_{column}", "basic", [column])
    op.create_index("ix_basic_created", "basic", ["created_start", "created_end"])
    op.create_index("ix_basic_subject_type_id", "basic", ["subject_type", "subject_id"])
    op.create_index("ix_basic_author_type_id", "basic", ["author_type", "author_id"])

    op.create_table(
        "basic_identifier",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        _parent(),
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_basic_identifier_basic_pk", "basic_identifier", ["basic_pk"])
    op.create_index("ix_basic_identifier_value", "basic_identifier", ["value"])

    op.create_table(
        "basic_code",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        _parent(),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_basic_code_basic_pk", "basic_code", ["basic_pk"])
    op.create_index("ix_basic_code_system_code", "basic_code", ["system", "code"])


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
