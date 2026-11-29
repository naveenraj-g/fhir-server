"""list: new resource - whole resource in `content` JSONB plus its search index

Revision ID: e7b0d4f2a685
Revises: d6a9c3e1f574
Create Date: 2026-11-29 00:00:00.000000

Creates the FHIR R4 List tables (see ListModel's docstring): `list_resource` with `content` and
its search columns, the index child tables `list_resource_identifier`, `list_resource_token`,
`list_resource_item` and `list_resource_note`, the `list_status` enum and the
`list_resource_pub_seq` sequence (public ids from 660000). List is a new resource, so there is no
old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "e7b0d4f2a685"
down_revision: str | None = "d6a9c3e1f574"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = ("current", "retired", "entered-in-error")
_REFERENCE_PREFIXES = ("subject", "encounter", "source")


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
            "list_pk",
            sa.BigInteger(),
            sa.ForeignKey("list_resource.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_list_pk", name, ["list_pk"])


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="list_status").create(bind, checkfirst=True)
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS list_resource_pub_seq START WITH 660000 INCREMENT BY 1"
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
        "list_resource",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "list_resource_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('list_resource_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="list_status", create_type=False),
            nullable=True,
        ),
        _timestamp("date_start"),
        _timestamp("date_end"),
        _string("title"),
        _string("title_norm"),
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
    op.create_index("ix_list_resource_id", "list_resource", ["id"])
    op.create_index(
        "ix_list_resource_list_resource_id",
        "list_resource",
        ["list_resource_id"],
        unique=True,
    )
    for column in ("status", "encounter_id", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_list_resource_{column}", "list_resource", [column])
    op.create_index(
        "ix_list_resource_date", "list_resource", ["date_start", "date_end"]
    )
    for prefix in ("subject", "source"):
        op.create_index(
            f"ix_list_resource_{prefix}_type_id",
            "list_resource",
            [f"{prefix}_type", f"{prefix}_id"],
        )
    # text_pattern_ops: lets the default `title_norm LIKE 'value%'` use the index.
    op.create_index(
        "ix_list_resource_title_norm",
        "list_resource",
        ["title_norm"],
        postgresql_ops={"title_norm": "text_pattern_ops"},
    )

    _child_table(
        "list_resource_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_list_resource_identifier_value", "list_resource_identifier", ["value"]
    )

    _child_table(
        "list_resource_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_list_resource_token_param_code", "list_resource_token", ["param", "code"]
    )

    _child_table(
        "list_resource_item",
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_list_resource_item_type_id",
        "list_resource_item",
        ["reference_type", "reference_id"],
    )

    _child_table("list_resource_note", _string("text"), _string("text_norm"))


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
