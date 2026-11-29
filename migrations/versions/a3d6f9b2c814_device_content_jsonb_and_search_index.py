"""device: new resource - whole resource in `content` JSONB plus its search index

Revision ID: a3d6f9b2c814
Revises: f1b4c7d0e529
Create Date: 2026-11-29 00:00:00.000000

Creates the FHIR R4 Device tables (see DeviceModel's docstring): `device` with `content` and one
column per 0..1 search parameter, the index child tables `device_identifier`, `device_type`,
`device_search_name` (the `device-name` parameter) and `device_udi`, the `device_status` enum and
the `device_pub_seq` sequence (public ids from 630000). Device is a new resource, so there is no
old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a3d6f9b2c814"
down_revision: str | None = "f1b4c7d0e529"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = ("active", "inactive", "entered-in-error", "unknown")
_REFERENCE_PREFIXES = ("patient", "owner", "location")
_PATTERN_OPS = "text_pattern_ops"


def _string(name: str) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=True)


def _child_table(name: str, *columns: sa.Column) -> None:
    """An index child table: its own id, the parent's internal id, and the given columns."""
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "device_pk", sa.BigInteger(), sa.ForeignKey("device.id"), nullable=False
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_device_pk", name, ["device_pk"])


def upgrade() -> None:
    postgresql.ENUM(*_STATUS, name="device_status").create(
        op.get_bind(), checkfirst=True
    )
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS device_pub_seq START WITH 630000 INCREMENT BY 1"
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
        "device",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "device_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('device_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="device_status", create_type=False),
            nullable=True,
        ),
        _string("manufacturer"),
        _string("manufacturer_norm"),
        _string("model_number"),
        _string("model_number_norm"),
        _string("url"),
        *reference_columns,
        sa.Column("tenant_id", sa.String(), nullable=False),
        sa.Column("created_by", sa.String(), nullable=False),
        sa.Column("updated_by", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=True,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_device_id", "device", ["id"])
    op.create_index("ix_device_device_id", "device", ["device_id"], unique=True)
    for column in (
        "status",
        "url",
        "patient_id",
        "owner_id",
        "location_id",
        "tenant_id",
        "created_at",
        "updated_at",
    ):
        op.create_index(f"ix_device_{column}", "device", [column])
    # text_pattern_ops: lets the default `x_norm LIKE 'value%'` use the index.
    op.create_index(
        "ix_device_manufacturer_norm",
        "device",
        ["manufacturer_norm"],
        postgresql_ops={"manufacturer_norm": _PATTERN_OPS},
    )

    _child_table(
        "device_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index("ix_device_identifier_value", "device_identifier", ["value"])

    _child_table(
        "device_type",
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index("ix_device_type_code", "device_type", ["code"])

    _child_table("device_search_name", _string("name"), _string("name_norm"))
    op.create_index(
        "ix_device_search_name_name_norm",
        "device_search_name",
        ["name_norm"],
        postgresql_ops={"name_norm": _PATTERN_OPS},
    )

    _child_table(
        "device_udi",
        _string("carrier_hrf"),
        _string("carrier_hrf_norm"),
        _string("device_identifier"),
        _string("device_identifier_norm"),
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
