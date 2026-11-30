"""payment_notice: new resource - whole resource in `content` JSONB plus its search index

Revision ID: f0c3a7e5b928
Revises: e9b2d6f4a817
Create Date: 2026-11-30 00:00:00.000000

Creates the FHIR R4 PaymentNotice tables (see PaymentNoticeModel's docstring): `payment_notice`
with `content` and its search columns, the index child tables `payment_notice_identifier` and
`payment_notice_payment_status`, the `payment_notice_status` enum and the
`payment_notice_pub_seq` sequence (public ids from 730000). PaymentNotice is a new resource, so
there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f0c3a7e5b928"
down_revision: str | None = "e9b2d6f4a817"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "payment_notice"
_STATUS = ("active", "cancelled", "draft", "entered-in-error")
_STATUS_ENUM = "payment_notice_status"
_REFERENCE_PREFIXES = ("request", "response", "provider")


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _child_table(name: str, indexed: str, *columns: sa.Column) -> None:
    """An index child table: its own id, the parent's internal id, and the given columns."""
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "payment_notice_pk",
            sa.BigInteger(),
            sa.ForeignKey(f"{_TABLE}.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_payment_notice_pk", name, ["payment_notice_pk"])
    op.create_index(f"ix_{name}_{indexed}", name, [indexed])


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name=_STATUS_ENUM).create(bind, checkfirst=True)
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS payment_notice_pub_seq "
        "START WITH 730000 INCREMENT BY 1"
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
            "payment_notice_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('payment_notice_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name=_STATUS_ENUM, create_type=False),
            nullable=True,
        ),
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
        "ix_payment_notice_payment_notice_id",
        _TABLE,
        ["payment_notice_id"],
        unique=True,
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

    _child_table(
        f"{_TABLE}_identifier",
        "value",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    _child_table(
        f"{_TABLE}_payment_status",
        "code",
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
