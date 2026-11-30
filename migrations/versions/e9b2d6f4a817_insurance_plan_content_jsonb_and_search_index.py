"""insurance_plan: new resource - whole resource in `content` JSONB plus its search index

Revision ID: e9b2d6f4a817
Revises: d8a1c5e3f796
Create Date: 2026-11-30 00:00:00.000000

Creates the FHIR R4 InsurancePlan tables (see InsurancePlanModel's docstring): `insurance_plan`
with `content` and its search columns, the index child tables `insurance_plan_identifier`,
`insurance_plan_type`, `insurance_plan_address` and `insurance_plan_endpoint`, the
`insurance_plan_status` enum and the `insurance_plan_pub_seq` sequence (public ids from 360000).
The shared `address_use` enum already exists. InsurancePlan is a new resource, so there is no old
data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "e9b2d6f4a817"
down_revision: str | None = "d8a1c5e3f796"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = ("draft", "active", "retired", "unknown")
_ADDRESS_USE = ("home", "work", "temp", "old", "billing")
_REFERENCE_PREFIXES = ("owned_by", "administered_by")


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _strings(name: str) -> sa.Column:
    return sa.Column(name, postgresql.ARRAY(sa.String()), nullable=True)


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
            "insurance_plan_pk",
            sa.BigInteger(),
            sa.ForeignKey("insurance_plan.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_insurance_plan_pk", name, ["insurance_plan_pk"])


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="insurance_plan_status").create(
        bind, checkfirst=True
    )
    address_use = postgresql.ENUM(*_ADDRESS_USE, name="address_use", create_type=False)
    address_use.create(bind, checkfirst=True)
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS insurance_plan_pub_seq "
        "START WITH 360000 INCREMENT BY 1"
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
        "insurance_plan",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "insurance_plan_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('insurance_plan_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="insurance_plan_status", create_type=False),
            nullable=True,
        ),
        _string("name"),
        _string("name_norm"),
        _strings("alias"),
        _strings("alias_norm"),
        _string("name_phonetic"),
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
    op.create_index("ix_insurance_plan_id", "insurance_plan", ["id"])
    op.create_index(
        "ix_insurance_plan_insurance_plan_id",
        "insurance_plan",
        ["insurance_plan_id"],
        unique=True,
    )
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_insurance_plan_{column}", "insurance_plan", [column])
    op.create_index(
        "ix_insurance_plan_name_norm",
        "insurance_plan",
        ["name_norm"],
        postgresql_ops={"name_norm": "text_pattern_ops"},
    )
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_insurance_plan_{prefix}_type_id",
            "insurance_plan",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "insurance_plan_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_insurance_plan_identifier_value", "insurance_plan_identifier", ["value"]
    )

    _child_table(
        "insurance_plan_type",
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index("ix_insurance_plan_type_code", "insurance_plan_type", ["code"])

    parts = ("city", "district", "state", "postal_code", "country")
    _child_table(
        "insurance_plan_address",
        sa.Column("use", address_use, nullable=True),
        _string("text"),
        _string("text_norm"),
        _strings("line"),
        _strings("line_norm"),
        *(_string(name) for part in parts for name in (part, f"{part}_norm")),
    )

    _child_table(
        "insurance_plan_endpoint",
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_insurance_plan_endpoint_reference_id",
        "insurance_plan_endpoint",
        ["reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
