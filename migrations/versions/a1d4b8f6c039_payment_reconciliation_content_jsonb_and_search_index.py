"""payment_reconciliation: new resource - `content` JSONB plus its search index

Revision ID: a1d4b8f6c039
Revises: f0c3a7e5b928
Create Date: 2026-11-30 00:00:00.000000

Creates the FHIR R4 PaymentReconciliation tables (see PaymentReconciliationModel's docstring):
`payment_reconciliation` with `content` and its search columns, the index child table
`payment_reconciliation_identifier`, the `payment_reconciliation_status` and `..._outcome` enums
and the `payment_reconciliation_pub_seq` sequence (public ids from 740000). It is a new
resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a1d4b8f6c039"
down_revision: str | None = "f0c3a7e5b928"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "payment_reconciliation"
_STATUS = ("active", "cancelled", "draft", "entered-in-error")
_STATUS_ENUM = "payment_reconciliation_status"
_OUTCOME = ("queued", "complete", "error", "partial")
_OUTCOME_ENUM = "payment_reconciliation_outcome"
_REFERENCE_PREFIXES = ("payment_issuer", "request", "requestor")


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name=_STATUS_ENUM).create(bind, checkfirst=True)
    postgresql.ENUM(*_OUTCOME, name=_OUTCOME_ENUM).create(bind, checkfirst=True)
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS payment_reconciliation_pub_seq "
        "START WITH 740000 INCREMENT BY 1"
    )

    reference_columns = []
    for prefix in _REFERENCE_PREFIXES:
        reference_columns += [
            _string(f"{prefix}_reference"),
            _string(f"{prefix}_type"),
            sa.Column(f"{prefix}_id", sa.BigInteger(), nullable=True),
            _string(f"{prefix}_identifier_system"),
            _string(f"{prefix}_identifier_value"),
        ]

    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "payment_reconciliation_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('payment_reconciliation_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name=_STATUS_ENUM, create_type=False),
            nullable=True,
        ),
        sa.Column(
            "outcome",
            postgresql.ENUM(*_OUTCOME, name=_OUTCOME_ENUM, create_type=False),
            nullable=True,
        ),
        _string("disposition"),
        _string("disposition_norm"),
        _timestamp("created_start"),
        _timestamp("created_end"),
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
    op.create_index(f"ix_{_TABLE}_id", _TABLE, ["id"])
    op.create_index(
        "ix_payment_reconciliation_payment_reconciliation_id",
        _TABLE,
        ["payment_reconciliation_id"],
        unique=True,
    )
    # text_pattern_ops: lets the default `..._norm LIKE 'value%'` use the index.
    op.create_index(
        f"ix_{_TABLE}_disposition_norm",
        _TABLE,
        ["disposition_norm"],
        postgresql_ops={"disposition_norm": "text_pattern_ops"},
    )
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_{_TABLE}_{column}", _TABLE, [column])
    op.create_index(f"ix_{_TABLE}_created", _TABLE, ["created_start", "created_end"])
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_{_TABLE}_{prefix}_type_id",
            _TABLE,
            [f"{prefix}_type", f"{prefix}_id"],
        )

    identifier = f"{_TABLE}_identifier"
    op.create_table(
        identifier,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "reconciliation_pk",
            sa.BigInteger(),
            sa.ForeignKey(f"{_TABLE}.id"),
            nullable=False,
        ),
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        f"ix_{identifier}_reconciliation_pk", identifier, ["reconciliation_pk"]
    )
    op.create_index(f"ix_{identifier}_value", identifier, ["value"])


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
