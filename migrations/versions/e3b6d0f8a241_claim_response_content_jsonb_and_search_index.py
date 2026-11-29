"""claim_response: new resource - `content` JSONB plus its search index

Revision ID: e3b6d0f8a241
Revises: d2a5c9e7f130
Create Date: 2026-11-29 00:00:00.000000

Creates the FHIR R4 ClaimResponse tables (see ClaimResponseModel's docstring):
`claim_response` with `content` and its search columns, the index child table
`claim_response_identifier`, the `claim_response_status`, `..._use` and `..._outcome` enums and
the `claim_response_pub_seq` sequence (public ids from 180000). It is a new resource, so there
is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "e3b6d0f8a241"
down_revision: str | None = "d2a5c9e7f130"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "claim_response"
_STATUS = ("active", "cancelled", "draft", "entered-in-error")
_STATUS_ENUM = "claim_response_status"
_OUTCOME = ("queued", "complete", "error", "partial")
_OUTCOME_ENUM = "claim_response_outcome"
_USE = ("claim", "preauthorization", "predetermination")
_USE_ENUM = "claim_response_use"
_REFERENCE_PREFIXES = ("patient", "request", "requestor", "insurer")


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name=_STATUS_ENUM).create(bind, checkfirst=True)
    postgresql.ENUM(*_OUTCOME, name=_OUTCOME_ENUM).create(bind, checkfirst=True)
    postgresql.ENUM(*_USE, name=_USE_ENUM).create(bind, checkfirst=True)
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS claim_response_pub_seq "
        "START WITH 180000 INCREMENT BY 1"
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
            "claim_response_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('claim_response_pub_seq')"),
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
        sa.Column(
            "use",
            postgresql.ENUM(*_USE, name=_USE_ENUM, create_type=False),
            nullable=True,
        ),
        _timestamp("payment_date_start"),
        _timestamp("payment_date_end"),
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
        f"ix_{_TABLE}_claim_response_id",
        _TABLE,
        ["claim_response_id"],
        unique=True,
    )
    op.create_index(
        f"ix_{_TABLE}_payment_date",
        _TABLE,
        ["payment_date_start", "payment_date_end"],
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
            "claim_response_pk",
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
        f"ix_{identifier}_claim_response_pk", identifier, ["claim_response_pk"]
    )
    op.create_index(f"ix_{identifier}_value", identifier, ["value"])


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
