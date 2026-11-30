"""media: new resource - whole resource in `content` JSONB plus its search index

Revision ID: c3f6d0b8e251
Revises: b2e5c9a7d140
Create Date: 2026-11-30 00:00:00.000000

Creates the FHIR R4 Media tables (see MediaModel's docstring): `media` with `content` and its
search columns, the index child tables `media_identifier`, `media_token` and `media_reference`,
the `media_status` enum and the `media_pub_seq` sequence (public ids from 760000). Media is a new
resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c3f6d0b8e251"
down_revision: str | None = "b2e5c9a7d140"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("subject", "encounter", "operator", "device")
_STATUS = (
    "preparation",
    "in-progress",
    "not-done",
    "on-hold",
    "stopped",
    "completed",
    "entered-in-error",
    "unknown",
)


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
            "media_pk",
            sa.BigInteger(),
            sa.ForeignKey("media.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_media_pk", name, ["media_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS media_pub_seq START WITH 760000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="media_status").create(bind, checkfirst=True)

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
        "media",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "media_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('media_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="media_status", create_type=False),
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
    op.create_index("ix_media_id", "media", ["id"])
    op.create_index(
        "ix_media_media_id",
        "media",
        ["media_id"],
        unique=True,
    )
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_media_{column}", "media", [column])
    op.create_index(
        "ix_media_created",
        "media",
        ["created_start", "created_end"],
    )
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_media_{prefix}_type_id",
            "media",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "media_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index("ix_media_identifier_value", "media_identifier", ["value"])

    _child_table(
        "media_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index("ix_media_token_param_code", "media_token", ["param", "code"])

    _child_table(
        "media_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_media_reference_param_type_id",
        "media_reference",
        ["param", "reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
