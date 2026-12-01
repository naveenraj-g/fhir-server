"""nutrition_order: new resource - whole resource in `content` JSONB plus its search index

Revision ID: a7d0b4f2c695
Revises: f6c9a3e1b584
Create Date: 2026-12-01 00:00:00.000000

Creates the FHIR R4 NutritionOrder tables (see NutritionOrderModel's docstring):
`nutrition_order` with `content` and its search columns, the index child tables
`nutrition_order_identifier`, `nutrition_order_token`, `nutrition_order_reference` and
`nutrition_order_instantiates_uri`, the `nutrition_order_status` enum and the
`nutrition_order_pub_seq` sequence (public ids from 790000). NutritionOrder is a new resource,
so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a7d0b4f2c695"
down_revision: str | None = "f6c9a3e1b584"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("patient", "encounter", "orderer")
_STATUS = (
    "draft",
    "active",
    "on-hold",
    "revoked",
    "completed",
    "entered-in-error",
    "unknown",
)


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
            "nutrition_order_pk",
            sa.BigInteger(),
            sa.ForeignKey("nutrition_order.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_nutrition_order_pk", name, ["nutrition_order_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS nutrition_order_pub_seq START WITH 790000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="nutrition_order_status").create(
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
        "nutrition_order",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "nutrition_order_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('nutrition_order_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="nutrition_order_status", create_type=False),
            nullable=True,
        ),
        _timestamp("date_start"),
        _timestamp("date_end"),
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
    op.create_index("ix_nutrition_order_id", "nutrition_order", ["id"])
    op.create_index(
        "ix_nutrition_order_nutrition_order_id",
        "nutrition_order",
        ["nutrition_order_id"],
        unique=True,
    )
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_nutrition_order_{column}", "nutrition_order", [column])
    op.create_index(
        "ix_nutrition_order_date", "nutrition_order", ["date_start", "date_end"]
    )
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_nutrition_order_{prefix}_type_id",
            "nutrition_order",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "nutrition_order_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_nutrition_order_identifier_value", "nutrition_order_identifier", ["value"]
    )

    _child_table(
        "nutrition_order_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_nutrition_order_token_param_code",
        "nutrition_order_token",
        ["param", "code"],
    )

    _child_table(
        "nutrition_order_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_nutrition_order_reference_param_type_id",
        "nutrition_order_reference",
        ["param", "reference_type", "reference_id"],
    )

    _child_table("nutrition_order_instantiates_uri", _string("uri", nullable=False))
    op.create_index(
        "ix_nutrition_order_instantiates_uri_uri",
        "nutrition_order_instantiates_uri",
        ["uri"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
