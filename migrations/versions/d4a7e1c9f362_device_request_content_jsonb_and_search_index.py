"""device_request: new resource - whole resource in `content` JSONB plus its search index

Revision ID: d4a7e1c9f362
Revises: c3f6d0b8e251
Create Date: 2026-11-30 00:00:00.000000

Creates the FHIR R4 DeviceRequest tables (see DeviceRequestModel's docstring): `device_request`
with `content` and its search columns, the index child tables `device_request_identifier`,
`device_request_token`, `device_request_reference` and `device_request_instantiates_uri`, the
`device_request_status` and `device_request_intent` enums and the `device_request_pub_seq`
sequence (public ids from 130000). DeviceRequest is a new resource, so there is no old data to
convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d4a7e1c9f362"
down_revision: str | None = "c3f6d0b8e251"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("subject", "encounter", "requester", "performer", "device")
_STATUS = (
    "draft",
    "active",
    "on-hold",
    "revoked",
    "completed",
    "entered-in-error",
    "unknown",
)
_INTENT = (
    "proposal",
    "plan",
    "directive",
    "order",
    "original-order",
    "reflex-order",
    "filler-order",
    "instance-order",
    "option",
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
            "device_request_pk",
            sa.BigInteger(),
            sa.ForeignKey("device_request.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_device_request_pk", name, ["device_request_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS device_request_pub_seq START WITH 130000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="device_request_status").create(
        bind, checkfirst=True
    )
    postgresql.ENUM(*_INTENT, name="device_request_intent").create(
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
        "device_request",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "device_request_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('device_request_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="device_request_status", create_type=False),
            nullable=True,
        ),
        sa.Column(
            "intent",
            postgresql.ENUM(*_INTENT, name="device_request_intent", create_type=False),
            nullable=True,
        ),
        _timestamp("authored_start"),
        _timestamp("authored_end"),
        _timestamp("event_start"),
        _timestamp("event_end"),
        _string("group_identifier_system"),
        _string("group_identifier_value"),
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
    op.create_index("ix_device_request_id", "device_request", ["id"])
    op.create_index(
        "ix_device_request_device_request_id",
        "device_request",
        ["device_request_id"],
        unique=True,
    )
    for column in (
        "status",
        "intent",
        "group_identifier_value",
        "tenant_id",
        "created_at",
        "updated_at",
    ):
        op.create_index(f"ix_device_request_{column}", "device_request", [column])
    for name in ("authored", "event"):
        op.create_index(
            f"ix_device_request_{name}",
            "device_request",
            [f"{name}_start", f"{name}_end"],
        )
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_device_request_{prefix}_type_id",
            "device_request",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "device_request_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_device_request_identifier_value", "device_request_identifier", ["value"]
    )

    _child_table(
        "device_request_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_device_request_token_param_code", "device_request_token", ["param", "code"]
    )

    _child_table(
        "device_request_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_device_request_reference_param_type_id",
        "device_request_reference",
        ["param", "reference_type", "reference_id"],
    )

    _child_table("device_request_instantiates_uri", _string("uri", nullable=False))
    op.create_index(
        "ix_device_request_instantiates_uri_uri",
        "device_request_instantiates_uri",
        ["uri"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
