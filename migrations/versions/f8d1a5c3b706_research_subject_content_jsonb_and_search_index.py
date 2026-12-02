"""research_subject: new resource - whole resource in `content` JSONB plus its search index

Revision ID: f8d1a5c3b706
Revises: e7c0f4b2a695
Create Date: 2026-12-02 00:00:00.000000

Creates the FHIR R4 ResearchSubject tables (see ResearchSubjectModel's docstring):
`research_subject` with `content` and its search columns, the index child table
`research_subject_identifier`, the `research_subject_status` enum and the
`research_subject_pub_seq` sequence (public ids from 900000). ResearchSubject is a new resource,
so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f8d1a5c3b706"
down_revision: str | None = "e7c0f4b2a695"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("study", "individual")
_STATUS = (
    "candidate",
    "eligible",
    "follow-up",
    "ineligible",
    "not-registered",
    "off-study",
    "on-study",
    "on-study-intervention",
    "on-study-observation",
    "pending-on-study",
    "potential-candidate",
    "screening",
    "withdrawn",
)


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _bigint(name: str) -> sa.Column:
    return sa.Column(name, sa.BigInteger(), nullable=True)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS research_subject_pub_seq START WITH 900000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="research_subject_status").create(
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
        "research_subject",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "research_subject_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('research_subject_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(
                *_STATUS, name="research_subject_status", create_type=False
            ),
            nullable=True,
        ),
        _timestamp("period_start"),
        _timestamp("period_end"),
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
    op.create_index("ix_research_subject_id", "research_subject", ["id"])
    op.create_index(
        "ix_research_subject_research_subject_id",
        "research_subject",
        ["research_subject_id"],
        unique=True,
    )
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_research_subject_{column}", "research_subject", [column])
    op.create_index(
        "ix_research_subject_period", "research_subject", ["period_start", "period_end"]
    )
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_research_subject_{prefix}_type_id",
            "research_subject",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    op.create_table(
        "research_subject_identifier",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "research_subject_pk",
            sa.BigInteger(),
            sa.ForeignKey("research_subject.id"),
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
        "ix_research_subject_identifier_research_subject_pk",
        "research_subject_identifier",
        ["research_subject_pk"],
    )
    op.create_index(
        "ix_research_subject_identifier_value", "research_subject_identifier", ["value"]
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
