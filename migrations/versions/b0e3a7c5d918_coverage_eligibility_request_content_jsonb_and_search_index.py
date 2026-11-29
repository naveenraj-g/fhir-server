"""coverage_eligibility_request: new resource - `content` JSONB plus its search index

Revision ID: b0e3a7c5d918
Revises: a9d2f6b4c807
Create Date: 2026-11-29 00:00:00.000000

Creates the FHIR R4 CoverageEligibilityRequest tables (see CoverageEligibilityRequestModel's
docstring): `coverage_eligibility_request` with `content` and its search columns, the index
child table `coverage_eligibility_request_identifier`, the
`coverage_eligibility_request_status` enum and the `coverage_eligibility_request_pub_seq`
sequence (public ids from 670000). It is a new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b0e3a7c5d918"
down_revision: str | None = "a9d2f6b4c807"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "coverage_eligibility_request"
_STATUS = ("active", "cancelled", "draft", "entered-in-error")
_STATUS_ENUM = "coverage_eligibility_request_status"
_REFERENCE_PREFIXES = ("patient", "enterer", "provider", "facility")


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name=_STATUS_ENUM).create(bind, checkfirst=True)
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS coverage_eligibility_request_pub_seq "
        "START WITH 670000 INCREMENT BY 1"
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
            "coverage_eligibility_request_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('coverage_eligibility_request_pub_seq')"),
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
        f"ix_{_TABLE}_coverage_eligibility_request_id",
        _TABLE,
        ["coverage_eligibility_request_id"],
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

    identifier = f"{_TABLE}_identifier"
    op.create_table(
        identifier,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "request_pk",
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
    op.create_index(f"ix_{identifier}_request_pk", identifier, ["request_pk"])
    op.create_index(f"ix_{identifier}_value", identifier, ["value"])


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
