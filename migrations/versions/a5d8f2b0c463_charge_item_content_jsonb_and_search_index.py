"""charge_item: new resource - whole resource in `content` JSONB plus its search index

Revision ID: a5d8f2b0c463
Revises: f4c7e1a9b352
Create Date: 2026-11-30 00:00:00.000000

Creates the FHIR R4 ChargeItem tables (see ChargeItemModel's docstring): `charge_item` with
`content` and its search columns, the index child tables `charge_item_identifier`,
`charge_item_token` and `charge_item_reference` and the `charge_item_pub_seq` sequence (public
ids from 700000). R4 defines no status search parameter, so there is no enum. ChargeItem is a new
resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a5d8f2b0c463"
down_revision: str | None = "f4c7e1a9b352"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = (
    "subject",
    "context",
    "enterer",
    "performing_organization",
    "requesting_organization",
)


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _bigint(name: str) -> sa.Column:
    return sa.Column(name, sa.BigInteger(), nullable=True)


def _numeric(name: str) -> sa.Column:
    return sa.Column(name, sa.Numeric(), nullable=True)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _child_table(name: str, *columns: sa.Column) -> None:
    """An index child table: its own id, the parent's internal id, and the given columns."""
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "charge_item_pk",
            sa.BigInteger(),
            sa.ForeignKey("charge_item.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_charge_item_pk", name, ["charge_item_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS charge_item_pub_seq "
        "START WITH 700000 INCREMENT BY 1"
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
        "charge_item",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "charge_item_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('charge_item_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        _timestamp("occurrence_start"),
        _timestamp("occurrence_end"),
        _timestamp("entered_start"),
        _timestamp("entered_end"),
        _numeric("factor_override"),
        _numeric("quantity_value"),
        _string("quantity_system"),
        _string("quantity_code"),
        _string("quantity_unit"),
        _numeric("price_value"),
        _string("price_system"),
        _string("price_code"),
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
    op.create_index("ix_charge_item_id", "charge_item", ["id"])
    op.create_index(
        "ix_charge_item_charge_item_id", "charge_item", ["charge_item_id"], unique=True
    )
    for column in ("tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_charge_item_{column}", "charge_item", [column])
    for name in ("occurrence", "entered"):
        op.create_index(
            f"ix_charge_item_{name}", "charge_item", [f"{name}_start", f"{name}_end"]
        )
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_charge_item_{prefix}_type_id",
            "charge_item",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "charge_item_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_charge_item_identifier_value", "charge_item_identifier", ["value"]
    )

    _child_table(
        "charge_item_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_charge_item_token_param_code", "charge_item_token", ["param", "code"]
    )

    _child_table(
        "charge_item_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_charge_item_reference_param_type_id",
        "charge_item_reference",
        ["param", "reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
