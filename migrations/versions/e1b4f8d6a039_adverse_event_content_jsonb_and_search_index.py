"""adverse_event: new resource - whole resource in `content` JSONB plus its search index

Revision ID: e1b4f8d6a039
Revises: d0a3e7c5f928
Create Date: 2026-12-01 00:00:00.000000

Creates the FHIR R4 AdverseEvent tables (see AdverseEventModel's docstring): `adverse_event`
with `content` and its search columns, the index child tables `adverse_event_token` and
`adverse_event_reference`, the `adverse_event_actuality` enum and the `adverse_event_pub_seq`
sequence (public ids from 830000). AdverseEvent is a new resource, so there is no old data to
convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "e1b4f8d6a039"
down_revision: str | None = "d0a3e7c5f928"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("subject", "location", "recorder")
_ACTUALITY = ("actual", "potential")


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
            "adverse_event_pk",
            sa.BigInteger(),
            sa.ForeignKey("adverse_event.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_adverse_event_pk", name, ["adverse_event_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS adverse_event_pub_seq START WITH 830000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_ACTUALITY, name="adverse_event_actuality").create(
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
        "adverse_event",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "adverse_event_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('adverse_event_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "actuality",
            postgresql.ENUM(
                *_ACTUALITY, name="adverse_event_actuality", create_type=False
            ),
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
    op.create_index("ix_adverse_event_id", "adverse_event", ["id"])
    op.create_index(
        "ix_adverse_event_adverse_event_id",
        "adverse_event",
        ["adverse_event_id"],
        unique=True,
    )
    for column in ("actuality", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_adverse_event_{column}", "adverse_event", [column])
    op.create_index(
        "ix_adverse_event_date",
        "adverse_event",
        ["date_start", "date_end"],
    )
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_adverse_event_{prefix}_type_id",
            "adverse_event",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "adverse_event_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_adverse_event_token_param_code", "adverse_event_token", ["param", "code"]
    )

    _child_table(
        "adverse_event_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_adverse_event_reference_param_type_id",
        "adverse_event_reference",
        ["param", "reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
