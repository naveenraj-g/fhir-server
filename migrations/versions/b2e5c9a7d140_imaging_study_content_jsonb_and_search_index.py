"""imaging_study: new resource - whole resource in `content` JSONB plus its search index

Revision ID: b2e5c9a7d140
Revises: a1d4b8f6c039
Create Date: 2026-11-30 00:00:00.000000

Creates the FHIR R4 ImagingStudy tables (see ImagingStudyModel's docstring): `imaging_study`
with `content` and its search columns, the index child tables `imaging_study_identifier`,
`imaging_study_token` and `imaging_study_reference`, the `imaging_study_status` enum and the
`imaging_study_pub_seq` sequence (public ids from 750000). ImagingStudy is a new resource, so
there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b2e5c9a7d140"
down_revision: str | None = "a1d4b8f6c039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("subject", "encounter", "referrer")
_STATUS = ("registered", "available", "cancelled", "entered-in-error", "unknown")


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
            "imaging_study_pk",
            sa.BigInteger(),
            sa.ForeignKey("imaging_study.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_imaging_study_pk", name, ["imaging_study_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS imaging_study_pub_seq "
        "START WITH 750000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="imaging_study_status").create(bind, checkfirst=True)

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
        "imaging_study",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "imaging_study_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('imaging_study_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="imaging_study_status", create_type=False),
            nullable=True,
        ),
        _timestamp("started_start"),
        _timestamp("started_end"),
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
    op.create_index("ix_imaging_study_id", "imaging_study", ["id"])
    op.create_index(
        "ix_imaging_study_imaging_study_id",
        "imaging_study",
        ["imaging_study_id"],
        unique=True,
    )
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_imaging_study_{column}", "imaging_study", [column])
    op.create_index(
        "ix_imaging_study_started",
        "imaging_study",
        ["started_start", "started_end"],
    )
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_imaging_study_{prefix}_type_id",
            "imaging_study",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "imaging_study_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_imaging_study_identifier_value", "imaging_study_identifier", ["value"]
    )

    _child_table(
        "imaging_study_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_imaging_study_token_param_code", "imaging_study_token", ["param", "code"]
    )

    _child_table(
        "imaging_study_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_imaging_study_reference_param_type_id",
        "imaging_study_reference",
        ["param", "reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
