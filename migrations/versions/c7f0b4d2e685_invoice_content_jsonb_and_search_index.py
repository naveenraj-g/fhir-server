"""invoice: new resource - whole resource in `content` JSONB plus its search index

Revision ID: c7f0b4d2e685
Revises: b6e9a3c1d574
Create Date: 2026-11-30 00:00:00.000000

Creates the FHIR R4 Invoice tables (see InvoiceModel's docstring): `invoice` with `content` and
its search columns, the index child tables `invoice_identifier`, `invoice_token` and
`invoice_participant`, the `invoice_status` enum and the `invoice_pub_seq` sequence (public ids
from 210000). Invoice is a new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c7f0b4d2e685"
down_revision: str | None = "b6e9a3c1d574"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("subject", "recipient", "issuer", "account")
_STATUS = ("draft", "issued", "balanced", "cancelled", "entered-in-error")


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
            "invoice_pk",
            sa.BigInteger(),
            sa.ForeignKey("invoice.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_invoice_pk", name, ["invoice_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS invoice_pub_seq START WITH 210000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="invoice_status").create(bind, checkfirst=True)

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
        "invoice",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "invoice_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('invoice_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="invoice_status", create_type=False),
            nullable=True,
        ),
        _timestamp("date_start"),
        _timestamp("date_end"),
        _numeric("total_net_value"),
        _string("total_net_system"),
        _string("total_net_code"),
        _numeric("total_gross_value"),
        _string("total_gross_system"),
        _string("total_gross_code"),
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
    op.create_index("ix_invoice_id", "invoice", ["id"])
    op.create_index("ix_invoice_invoice_id", "invoice", ["invoice_id"], unique=True)
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_invoice_{column}", "invoice", [column])
    op.create_index("ix_invoice_date", "invoice", ["date_start", "date_end"])
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_invoice_{prefix}_type_id",
            "invoice",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "invoice_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index("ix_invoice_identifier_value", "invoice_identifier", ["value"])

    _child_table(
        "invoice_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index("ix_invoice_token_param_code", "invoice_token", ["param", "code"])

    _child_table(
        "invoice_participant",
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_invoice_participant_type_id",
        "invoice_participant",
        ["reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
