"""supply_delivery: new resource - whole resource in `content` JSONB plus its search index

Revision ID: d0a3e7c5f928
Revises: c9f2d6b4e817
Create Date: 2026-12-01 00:00:00.000000

Creates the FHIR R4 SupplyDelivery tables (see SupplyDeliveryModel's docstring):
`supply_delivery` with `content` and its search columns, the index child tables
`supply_delivery_identifier` and `supply_delivery_reference`, the `supply_delivery_status` enum
and the `supply_delivery_pub_seq` sequence (public ids from 820000). SupplyDelivery is a new
resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d0a3e7c5f928"
down_revision: str | None = "c9f2d6b4e817"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("patient", "supplier")
_STATUS = ("in-progress", "completed", "abandoned", "entered-in-error")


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
            "supply_delivery_pk",
            sa.BigInteger(),
            sa.ForeignKey("supply_delivery.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_supply_delivery_pk", name, ["supply_delivery_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS supply_delivery_pub_seq START WITH 820000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="supply_delivery_status").create(
        bind, checkfirst=True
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
        "supply_delivery",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "supply_delivery_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('supply_delivery_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="supply_delivery_status", create_type=False),
            nullable=True,
        ),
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
    op.create_index("ix_supply_delivery_id", "supply_delivery", ["id"])
    op.create_index(
        "ix_supply_delivery_supply_delivery_id",
        "supply_delivery",
        ["supply_delivery_id"],
        unique=True,
    )
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_supply_delivery_{column}", "supply_delivery", [column])
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_supply_delivery_{prefix}_type_id",
            "supply_delivery",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "supply_delivery_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_supply_delivery_identifier_value", "supply_delivery_identifier", ["value"]
    )

    _child_table(
        "supply_delivery_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_supply_delivery_reference_param_type_id",
        "supply_delivery_reference",
        ["param", "reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
