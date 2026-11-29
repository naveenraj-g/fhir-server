"""coverage: new resource - whole resource in `content` JSONB plus its search index

Revision ID: a9d2f6b4c807
Revises: f8c1e5a3b796
Create Date: 2026-11-29 00:00:00.000000

Creates the FHIR R4 Coverage tables (see CoverageModel's docstring): `coverage` with `content`
and its search columns, the index child tables `coverage_identifier`, `coverage_token`,
`coverage_payor` and `coverage_class_value`, the `coverage_status` enum and the
`coverage_pub_seq` sequence (public ids from 240000). Coverage is a new resource, so there is no
old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a9d2f6b4c807"
down_revision: str | None = "f8c1e5a3b796"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = ("active", "cancelled", "draft", "entered-in-error")
_REFERENCE_PREFIXES = ("beneficiary", "subscriber", "policy_holder")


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
            "coverage_pk",
            sa.BigInteger(),
            sa.ForeignKey("coverage.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_coverage_pk", name, ["coverage_pk"])


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="coverage_status").create(bind, checkfirst=True)
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS coverage_pub_seq START WITH 240000 INCREMENT BY 1"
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
        "coverage",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "coverage_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('coverage_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="coverage_status", create_type=False),
            nullable=True,
        ),
        _string("dependent"),
        _string("dependent_norm"),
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
    op.create_index("ix_coverage_id", "coverage", ["id"])
    op.create_index("ix_coverage_coverage_id", "coverage", ["coverage_id"], unique=True)
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_coverage_{column}", "coverage", [column])
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_coverage_{prefix}_type_id",
            "coverage",
            [f"{prefix}_type", f"{prefix}_id"],
        )
    # text_pattern_ops: lets the default `..._norm LIKE 'value%'` use the index.
    op.create_index(
        "ix_coverage_dependent_norm",
        "coverage",
        ["dependent_norm"],
        postgresql_ops={"dependent_norm": "text_pattern_ops"},
    )

    _child_table(
        "coverage_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index("ix_coverage_identifier_value", "coverage_identifier", ["value"])

    _child_table(
        "coverage_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index("ix_coverage_token_param_code", "coverage_token", ["param", "code"])

    _child_table(
        "coverage_payor",
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_coverage_payor_type_id",
        "coverage_payor",
        ["reference_type", "reference_id"],
    )

    _child_table("coverage_class_value", _string("value"), _string("value_norm"))
    op.create_index(
        "ix_coverage_class_value_norm",
        "coverage_class_value",
        ["value_norm"],
        postgresql_ops={"value_norm": "text_pattern_ops"},
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
