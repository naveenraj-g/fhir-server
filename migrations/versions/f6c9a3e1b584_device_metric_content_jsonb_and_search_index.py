"""device_metric: new resource - whole resource in `content` JSONB plus its search index

Revision ID: f6c9a3e1b584
Revises: e5b8f2d0a473
Create Date: 2026-12-01 00:00:00.000000

Creates the FHIR R4 DeviceMetric tables (see DeviceMetricModel's docstring): `device_metric` with
`content` and its search columns, the index child tables `device_metric_identifier` and
`device_metric_token`, the `device_metric_category` enum and the `device_metric_pub_seq`
sequence (public ids from 780000). DeviceMetric is a new resource, so there is no old data to
convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f6c9a3e1b584"
down_revision: str | None = "e5b8f2d0a473"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("source", "parent")
_CATEGORY = ("measurement", "setting", "calculation", "unspecified")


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
            "device_metric_pk",
            sa.BigInteger(),
            sa.ForeignKey("device_metric.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_device_metric_pk", name, ["device_metric_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS device_metric_pub_seq START WITH 780000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_CATEGORY, name="device_metric_category").create(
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
        "device_metric",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "device_metric_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('device_metric_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "category",
            postgresql.ENUM(
                *_CATEGORY, name="device_metric_category", create_type=False
            ),
            nullable=True,
        ),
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
    op.create_index("ix_device_metric_id", "device_metric", ["id"])
    op.create_index(
        "ix_device_metric_device_metric_id",
        "device_metric",
        ["device_metric_id"],
        unique=True,
    )
    for column in ("category", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_device_metric_{column}", "device_metric", [column])
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_device_metric_{prefix}_type_id",
            "device_metric",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "device_metric_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_device_metric_identifier_value", "device_metric_identifier", ["value"]
    )

    _child_table(
        "device_metric_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_device_metric_token_param_code", "device_metric_token", ["param", "code"]
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
