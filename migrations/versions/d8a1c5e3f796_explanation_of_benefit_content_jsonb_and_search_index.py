"""explanation_of_benefit: new resource - whole resource in `content` JSONB plus its search
index

Revision ID: d8a1c5e3f796
Revises: c7f0b4d2e685
Create Date: 2026-11-30 00:00:00.000000

Creates the FHIR R4 ExplanationOfBenefit tables (see ExplanationOfBenefitModel's docstring):
`explanation_of_benefit` with `content` and its search columns, the index child tables
`explanation_of_benefit_identifier` and `explanation_of_benefit_reference`, the
`explanation_of_benefit_status` enum and the `explanation_of_benefit_pub_seq` sequence (public
ids from 720000). ExplanationOfBenefit is a new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d8a1c5e3f796"
down_revision: str | None = "c7f0b4d2e685"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = ("active", "cancelled", "draft", "entered-in-error")
_REFERENCE_PREFIXES = ("patient", "claim", "enterer", "provider", "facility", "payee")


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
            "benefit_pk",
            sa.BigInteger(),
            sa.ForeignKey("explanation_of_benefit.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_benefit_pk", name, ["benefit_pk"])


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="explanation_of_benefit_status").create(
        bind, checkfirst=True
    )
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS explanation_of_benefit_pub_seq START WITH 720000 INCREMENT BY 1"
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
        "explanation_of_benefit",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "explanation_of_benefit_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('explanation_of_benefit_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(
                *_STATUS, name="explanation_of_benefit_status", create_type=False
            ),
            nullable=True,
        ),
        _timestamp("created_start"),
        _timestamp("created_end"),
        _string("disposition"),
        _string("disposition_norm"),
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
    op.create_index("ix_explanation_of_benefit_id", "explanation_of_benefit", ["id"])
    op.create_index(
        "ix_explanation_of_benefit_explanation_of_benefit_id",
        "explanation_of_benefit",
        ["explanation_of_benefit_id"],
        unique=True,
    )
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(
            f"ix_explanation_of_benefit_{column}", "explanation_of_benefit", [column]
        )
    op.create_index(
        "ix_explanation_of_benefit_disposition_norm",
        "explanation_of_benefit",
        ["disposition_norm"],
        postgresql_ops={"disposition_norm": "text_pattern_ops"},
    )
    op.create_index(
        "ix_explanation_of_benefit_created",
        "explanation_of_benefit",
        ["created_start", "created_end"],
    )
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_explanation_of_benefit_{prefix}_type_id",
            "explanation_of_benefit",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "explanation_of_benefit_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_explanation_of_benefit_identifier_value",
        "explanation_of_benefit_identifier",
        ["value"],
    )

    _child_table(
        "explanation_of_benefit_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_explanation_of_benefit_reference_param_type_id",
        "explanation_of_benefit_reference",
        ["param", "reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
