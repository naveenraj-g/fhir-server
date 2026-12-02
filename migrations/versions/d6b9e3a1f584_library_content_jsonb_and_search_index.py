"""library: new resource - whole resource in `content` JSONB plus its search index

Revision ID: d6b9e3a1f584
Revises: c5a8d2f0e473
Create Date: 2026-12-02 00:00:00.000000

Creates the FHIR R4 Library tables (see LibraryModel's docstring): `library` with `content` and
its search columns, the index child tables `library_identifier`, `library_token`,
`library_context_quantity` and `library_reference` (whose parent column is `definition_pk`), the
`library_status` enum and the `library_pub_seq` sequence (public ids from 880000). Library is a
new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d6b9e3a1f584"
down_revision: str | None = "c5a8d2f0e473"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "library"
_STATUS = ("draft", "active", "retired", "unknown")
_STATUS_ENUM = "library_status"


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=True)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _child_table(name: str, *columns: sa.Column) -> None:
    """An index child table: its own id, the parent's internal id, and the given columns."""
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "definition_pk",
            sa.BigInteger(),
            sa.ForeignKey(f"{_TABLE}.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_definition_pk", name, ["definition_pk"])


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name=_STATUS_ENUM).create(bind, checkfirst=True)
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS library_pub_seq START WITH 880000 INCREMENT BY 1"
    )

    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "library_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('library_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name=_STATUS_ENUM, create_type=False),
            nullable=True,
        ),
        _string("url"),
        _string("version"),
        _string("name"),
        _string("name_norm"),
        _string("title"),
        _string("title_norm"),
        _text("description"),
        _text("description_norm"),
        _string("publisher"),
        _string("publisher_norm"),
        _timestamp("date_start"),
        _timestamp("date_end"),
        _timestamp("effective_start"),
        _timestamp("effective_end"),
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
    op.create_index(f"ix_{_TABLE}_id", _TABLE, ["id"])
    op.create_index(
        f"ix_{_TABLE}_library_id",
        _TABLE,
        ["library_id"],
        unique=True,
    )
    for column in (
        "status",
        "url",
        "name_norm",
        "title_norm",
        "tenant_id",
        "created_at",
        "updated_at",
    ):
        op.create_index(f"ix_{_TABLE}_{column}", _TABLE, [column])
    for name in ("date", "effective"):
        op.create_index(f"ix_{_TABLE}_{name}", _TABLE, [f"{name}_start", f"{name}_end"])

    _child_table(
        f"{_TABLE}_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(f"ix_{_TABLE}_identifier_value", f"{_TABLE}_identifier", ["value"])

    _child_table(
        f"{_TABLE}_token",
        _string("param", nullable=False),
        sa.Column("slot", sa.Integer(), nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        f"ix_{_TABLE}_token_param_code", f"{_TABLE}_token", ["param", "code"]
    )

    _child_table(
        f"{_TABLE}_context_quantity",
        sa.Column("slot", sa.Integer(), nullable=False),
        sa.Column("quantity_low", sa.Numeric(), nullable=True),
        sa.Column("quantity_high", sa.Numeric(), nullable=True),
        _string("quantity_system"),
        _string("quantity_code"),
        _string("quantity_unit"),
    )

    _child_table(
        f"{_TABLE}_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        sa.Column("reference_id", sa.BigInteger(), nullable=True),
    )
    op.create_index(
        f"ix_{_TABLE}_reference_param_type_id",
        f"{_TABLE}_reference",
        ["param", "reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
