"""message_header: new resource - whole resource in `content` JSONB plus its search index

Revision ID: b0a3d7f5e928
Revises: a9f2c6e4d817
Create Date: 2026-12-02 00:00:00.000000

Creates the FHIR R4 MessageHeader tables (see MessageHeaderModel's docstring): `message_header`
with `content` and its search columns, the index child tables `message_header_destination` and
`message_header_focus`, the `message_header_response_code` enum and the
`message_header_pub_seq` sequence (public ids from 920000). MessageHeader is a new resource, so
there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b0a3d7f5e928"
down_revision: str | None = "a9f2c6e4d817"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RESPONSE_CODE = ("ok", "transient-error", "fatal-error")
_ROW_REFERENCES = ("sender", "enterer", "author", "responsible")


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _bigint(name: str) -> sa.Column:
    return sa.Column(name, sa.BigInteger(), nullable=True)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _reference(prefix: str) -> list[sa.Column]:
    return [
        _string(f"{prefix}_reference"),
        _string(f"{prefix}_type"),
        _bigint(f"{prefix}_id"),
        _string(f"{prefix}_identifier_system"),
        _string(f"{prefix}_identifier_value"),
    ]


def _child_table(name: str, *columns: sa.Column) -> None:
    """An index child table: its own id, the parent's internal id, and the given columns."""
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "message_header_pk",
            sa.BigInteger(),
            sa.ForeignKey("message_header.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_message_header_pk", name, ["message_header_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS message_header_pub_seq START WITH 920000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_RESPONSE_CODE, name="message_header_response_code").create(
        bind, checkfirst=True
    )

    row_references = []
    for prefix in _ROW_REFERENCES:
        row_references += _reference(prefix)

    op.create_table(
        "message_header",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "message_header_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('message_header_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        _string("event_system"),
        _string("event_code"),
        sa.Column(
            "response_code",
            postgresql.ENUM(
                *_RESPONSE_CODE, name="message_header_response_code", create_type=False
            ),
            nullable=True,
        ),
        _string("response_identifier"),
        _string("source_name"),
        _string("source_name_norm"),
        _string("source_endpoint"),
        *row_references,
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
    op.create_index("ix_message_header_id", "message_header", ["id"])
    op.create_index(
        "ix_message_header_message_header_id",
        "message_header",
        ["message_header_id"],
        unique=True,
    )
    for column in (
        "response_code",
        "response_identifier",
        "source_endpoint",
        "tenant_id",
        "created_at",
        "updated_at",
    ):
        op.create_index(f"ix_message_header_{column}", "message_header", [column])
    op.create_index(
        "ix_message_header_event", "message_header", ["event_system", "event_code"]
    )
    op.create_index(
        "ix_message_header_source_name_norm", "message_header", ["source_name_norm"]
    )
    for prefix in _ROW_REFERENCES:
        op.create_index(
            f"ix_message_header_{prefix}_type_id",
            "message_header",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "message_header_destination",
        _string("name"),
        _string("name_norm"),
        _string("endpoint"),
        *_reference("receiver"),
        *_reference("target"),
    )
    op.create_index(
        "ix_message_header_destination_endpoint",
        "message_header_destination",
        ["endpoint"],
    )
    op.create_index(
        "ix_message_header_destination_receiver",
        "message_header_destination",
        ["receiver_type", "receiver_id"],
    )
    op.create_index(
        "ix_message_header_destination_target",
        "message_header_destination",
        ["target_type", "target_id"],
    )

    _child_table(
        "message_header_focus",
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_message_header_focus_type_id",
        "message_header_focus",
        ["reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
