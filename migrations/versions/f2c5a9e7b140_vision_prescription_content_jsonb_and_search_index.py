"""vision_prescription: new resource - whole resource in `content` JSONB plus its search index

Revision ID: f2c5a9e7b140
Revises: e1b4f8d6a039
Create Date: 2026-12-01 00:00:00.000000

Creates the FHIR R4 VisionPrescription tables (see VisionPrescriptionModel's docstring):
`vision_prescription` with `content` and its search columns, the index child table
`vision_prescription_identifier`, the `vision_prescription_status` enum and the
`vision_prescription_pub_seq` sequence (public ids from 840000). VisionPrescription is a new
resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f2c5a9e7b140"
down_revision: str | None = "e1b4f8d6a039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("patient", "encounter", "prescriber")
_STATUS = ("active", "cancelled", "draft", "entered-in-error")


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
            "vision_prescription_pk",
            sa.BigInteger(),
            sa.ForeignKey("vision_prescription.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        f"ix_{name}_vision_prescription_pk", name, ["vision_prescription_pk"]
    )


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS vision_prescription_pub_seq START WITH 840000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="vision_prescription_status").create(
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
        "vision_prescription",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "vision_prescription_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('vision_prescription_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(
                *_STATUS, name="vision_prescription_status", create_type=False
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
    op.create_index("ix_vision_prescription_id", "vision_prescription", ["id"])
    op.create_index(
        "ix_vision_prescription_vision_prescription_id",
        "vision_prescription",
        ["vision_prescription_id"],
        unique=True,
    )
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(
            f"ix_vision_prescription_{column}", "vision_prescription", [column]
        )
    op.create_index(
        "ix_vision_prescription_date", "vision_prescription", ["date_start", "date_end"]
    )
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_vision_prescription_{prefix}_type_id",
            "vision_prescription",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "vision_prescription_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_vision_prescription_identifier_value",
        "vision_prescription_identifier",
        ["value"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
