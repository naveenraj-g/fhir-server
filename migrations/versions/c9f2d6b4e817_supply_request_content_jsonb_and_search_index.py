"""supply_request: new resource - whole resource in `content` JSONB plus its search index

Revision ID: c9f2d6b4e817
Revises: b8e1c5a3d706
Create Date: 2026-12-01 00:00:00.000000

Creates the FHIR R4 SupplyRequest tables (see SupplyRequestModel's docstring): `supply_request`
with `content` and its search columns, the index child tables `supply_request_identifier`,
`supply_request_token` and `supply_request_reference`, the `supply_request_status` enum and the
`supply_request_pub_seq` sequence (public ids from 810000). SupplyRequest is a new resource, so
there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c9f2d6b4e817"
down_revision: str | None = "b8e1c5a3d706"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("requester", "deliver_to")
_STATUS = (
    "draft",
    "active",
    "suspended",
    "cancelled",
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
            "supply_request_pk",
            sa.BigInteger(),
            sa.ForeignKey("supply_request.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_supply_request_pk", name, ["supply_request_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS supply_request_pub_seq START WITH 810000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="supply_request_status").create(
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
        "supply_request",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "supply_request_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('supply_request_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="supply_request_status", create_type=False),
            nullable=True,
        ),
        _timestamp("authored_start"),
        _timestamp("authored_end"),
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
    op.create_index("ix_supply_request_id", "supply_request", ["id"])
    op.create_index(
        "ix_supply_request_supply_request_id",
        "supply_request",
        ["supply_request_id"],
        unique=True,
    )
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_supply_request_{column}", "supply_request", [column])
    op.create_index(
        "ix_supply_request_authored",
        "supply_request",
        ["authored_start", "authored_end"],
    )
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_supply_request_{prefix}_type_id",
            "supply_request",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "supply_request_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_supply_request_identifier_value", "supply_request_identifier", ["value"]
    )

    _child_table(
        "supply_request_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_supply_request_token_param_code", "supply_request_token", ["param", "code"]
    )

    _child_table(
        "supply_request_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_supply_request_reference_param_type_id",
        "supply_request_reference",
        ["param", "reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
