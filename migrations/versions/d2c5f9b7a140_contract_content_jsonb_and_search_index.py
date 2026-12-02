"""contract: new resource - whole resource in `content` JSONB plus its search index

Revision ID: d2c5f9b7a140
Revises: c1b4e8a6f039
Create Date: 2026-12-02 00:00:00.000000

Creates the FHIR R4 Contract tables (see ContractModel's docstring): `contract` with `content`
and its search columns, the index child tables `contract_identifier` and `contract_reference`,
the `contract_status` enum and the `contract_pub_seq` sequence (public ids from 940000).
Contract is a new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d2c5f9b7a140"
down_revision: str | None = "c1b4e8a6f039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = (
    "amended",
    "appended",
    "cancelled",
    "disputed",
    "entered-in-error",
    "executable",
    "executed",
    "negotiable",
    "offered",
    "policy",
    "rejected",
    "renewed",
    "revoked",
    "resolved",
    "terminated",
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
            "contract_pk",
            sa.BigInteger(),
            sa.ForeignKey("contract.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_contract_pk", name, ["contract_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS contract_pub_seq START WITH 940000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="contract_status").create(bind, checkfirst=True)

    op.create_table(
        "contract",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "contract_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('contract_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="contract_status", create_type=False),
            nullable=True,
        ),
        _timestamp("issued_start"),
        _timestamp("issued_end"),
        _string("url"),
        _string("instantiates_uri"),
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
    op.create_index("ix_contract_id", "contract", ["id"])
    op.create_index("ix_contract_contract_id", "contract", ["contract_id"], unique=True)
    for column in (
        "status",
        "url",
        "instantiates_uri",
        "tenant_id",
        "created_at",
        "updated_at",
    ):
        op.create_index(f"ix_contract_{column}", "contract", [column])
    op.create_index("ix_contract_issued", "contract", ["issued_start", "issued_end"])

    _child_table(
        "contract_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index("ix_contract_identifier_value", "contract_identifier", ["value"])

    _child_table(
        "contract_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_contract_reference_param_type_id",
        "contract_reference",
        ["param", "reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
