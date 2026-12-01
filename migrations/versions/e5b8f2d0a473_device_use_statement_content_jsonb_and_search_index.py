"""device_use_statement: new resource - whole resource in `content` JSONB plus its search index

Revision ID: e5b8f2d0a473
Revises: d4a7e1c9f362
Create Date: 2026-12-01 00:00:00.000000

Creates the FHIR R4 DeviceUseStatement tables (see DeviceUseStatementModel's docstring):
`device_use_statement` with `content` and its search columns, the index child table
`device_use_statement_identifier` and the `device_use_statement_pub_seq` sequence (public ids
from 770000). DeviceUseStatement is a new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "e5b8f2d0a473"
down_revision: str | None = "d4a7e1c9f362"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("subject", "device")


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
            "device_use_statement_pk",
            sa.BigInteger(),
            sa.ForeignKey("device_use_statement.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        f"ix_{name}_device_use_statement_pk", name, ["device_use_statement_pk"]
    )


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS device_use_statement_pub_seq START WITH 770000 INCREMENT BY 1"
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
        "device_use_statement",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "device_use_statement_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('device_use_statement_pub_seq')"),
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
    op.create_index("ix_device_use_statement_id", "device_use_statement", ["id"])
    op.create_index(
        "ix_device_use_statement_device_use_statement_id",
        "device_use_statement",
        ["device_use_statement_id"],
        unique=True,
    )
    for column in ("tenant_id", "created_at", "updated_at"):
        op.create_index(
            f"ix_device_use_statement_{column}", "device_use_statement", [column]
        )
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_device_use_statement_{prefix}_type_id",
            "device_use_statement",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "device_use_statement_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_device_use_statement_identifier_value",
        "device_use_statement_identifier",
        ["value"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
