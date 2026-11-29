"""charge_item_definition: new resource - `content` JSONB plus its search index

Revision ID: b6e9a3c1d574
Revises: a5d8f2b0c463
Create Date: 2026-11-30 00:00:00.000000

Creates the FHIR R4 ChargeItemDefinition tables (see ChargeItemDefinitionModel's docstring):
`charge_item_definition` with `content` and its search columns, the index child tables
`charge_item_definition_identifier`, `..._token` and `..._context_quantity`, the
`charge_item_definition_status` enum and the `charge_item_definition_pub_seq` sequence (public
ids from 710000). It is a new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b6e9a3c1d574"
down_revision: str | None = "a5d8f2b0c463"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "charge_item_definition"
_STATUS = ("draft", "active", "retired", "unknown")
_STATUS_ENUM = "charge_item_definition_status"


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
        "CREATE SEQUENCE IF NOT EXISTS charge_item_definition_pub_seq "
        "START WITH 710000 INCREMENT BY 1"
    )

    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "charge_item_definition_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('charge_item_definition_pub_seq')"),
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
        f"ix_{_TABLE}_charge_item_definition_id",
        _TABLE,
        ["charge_item_definition_id"],
        unique=True,
    )
    for column in (
        "status",
        "url",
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


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
