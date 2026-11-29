"""account: new resource - whole resource in `content` JSONB plus its search index

Revision ID: f4c7e1a9b352
Revises: e3b6d0f8a241
Create Date: 2026-11-30 00:00:00.000000

Creates the FHIR R4 Account tables (see AccountModel's docstring): `account` with `content` and
its search columns, the index child tables `account_identifier`, `account_token` and
`account_subject`, the `account_status` enum and the `account_pub_seq` sequence (public ids from
690000). Account is a new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f4c7e1a9b352"
down_revision: str | None = "e3b6d0f8a241"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = ("active", "inactive", "entered-in-error", "on-hold", "unknown")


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
            "account_pk", sa.BigInteger(), sa.ForeignKey("account.id"), nullable=False
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_account_pk", name, ["account_pk"])


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="account_status").create(bind, checkfirst=True)
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS account_pub_seq START WITH 690000 INCREMENT BY 1"
    )

    op.create_table(
        "account",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "account_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('account_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="account_status", create_type=False),
            nullable=True,
        ),
        _string("name"),
        _string("name_norm"),
        _timestamp("service_period_start"),
        _timestamp("service_period_end"),
        _string("owner_reference"),
        _string("owner_type"),
        _bigint("owner_id"),
        _string("owner_identifier_system"),
        _string("owner_identifier_value"),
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
    op.create_index("ix_account_id", "account", ["id"])
    op.create_index("ix_account_account_id", "account", ["account_id"], unique=True)
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_account_{column}", "account", [column])
    op.create_index(
        "ix_account_service_period",
        "account",
        ["service_period_start", "service_period_end"],
    )
    op.create_index("ix_account_owner_type_id", "account", ["owner_type", "owner_id"])
    # text_pattern_ops: lets the default `name_norm LIKE 'value%'` use the index.
    op.create_index(
        "ix_account_name_norm",
        "account",
        ["name_norm"],
        postgresql_ops={"name_norm": "text_pattern_ops"},
    )

    _child_table(
        "account_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index("ix_account_identifier_value", "account_identifier", ["value"])

    _child_table(
        "account_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index("ix_account_token_param_code", "account_token", ["param", "code"])

    _child_table(
        "account_subject",
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_account_subject_type_id",
        "account_subject",
        ["reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
