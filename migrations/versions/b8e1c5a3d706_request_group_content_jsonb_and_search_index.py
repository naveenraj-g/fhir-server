"""request_group: new resource - whole resource in `content` JSONB plus its search index

Revision ID: b8e1c5a3d706
Revises: a7d0b4f2c695
Create Date: 2026-12-01 00:00:00.000000

Creates the FHIR R4 RequestGroup tables (see RequestGroupModel's docstring): `request_group`
with `content` and its search columns, the index child tables `request_group_identifier`,
`request_group_token`, `request_group_reference` and `request_group_instantiates_uri`, the
`request_group_status`, `request_group_intent` and `request_group_priority` enums and the
`request_group_pub_seq` sequence (public ids from 800000). RequestGroup is a new resource, so
there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b8e1c5a3d706"
down_revision: str | None = "a7d0b4f2c695"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("subject", "encounter", "author")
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

_PRIORITY = ("routine", "urgent", "asap", "stat")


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
            "request_group_pk",
            sa.BigInteger(),
            sa.ForeignKey("request_group.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_request_group_pk", name, ["request_group_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS request_group_pub_seq START WITH 800000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="request_group_status").create(bind, checkfirst=True)
    postgresql.ENUM(*_INTENT, name="request_group_intent").create(bind, checkfirst=True)

    postgresql.ENUM(*_PRIORITY, name="request_group_priority").create(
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
        "request_group",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "request_group_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('request_group_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="request_group_status", create_type=False),
            nullable=True,
        ),
        sa.Column(
            "intent",
            postgresql.ENUM(*_INTENT, name="request_group_intent", create_type=False),
            nullable=True,
        ),
        sa.Column(
            "priority",
            postgresql.ENUM(
                *_PRIORITY, name="request_group_priority", create_type=False
            ),
            nullable=True,
        ),
        _timestamp("authored_start"),
        _timestamp("authored_end"),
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
    op.create_index("ix_request_group_id", "request_group", ["id"])
    op.create_index(
        "ix_request_group_request_group_id",
        "request_group",
        ["request_group_id"],
        unique=True,
    )
    for column in (
        "status",
        "intent",
        "priority",
        "group_identifier_value",
        "tenant_id",
        "created_at",
        "updated_at",
    ):
        op.create_index(f"ix_request_group_{column}", "request_group", [column])
    op.create_index(
        "ix_request_group_authored",
        "request_group",
        ["authored_start", "authored_end"],
    )
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_request_group_{prefix}_type_id",
            "request_group",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "request_group_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_request_group_identifier_value", "request_group_identifier", ["value"]
    )

    _child_table(
        "request_group_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_request_group_token_param_code", "request_group_token", ["param", "code"]
    )

    _child_table(
        "request_group_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_request_group_reference_param_type_id",
        "request_group_reference",
        ["param", "reference_type", "reference_id"],
    )

    _child_table("request_group_instantiates_uri", _string("uri", nullable=False))
    op.create_index(
        "ix_request_group_instantiates_uri_uri",
        "request_group_instantiates_uri",
        ["uri"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
