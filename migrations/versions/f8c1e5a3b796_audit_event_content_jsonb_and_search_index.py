"""audit_event: new resource - whole resource in `content` JSONB plus its search index

Revision ID: f8c1e5a3b796
Revises: e7b0d4f2a685
Create Date: 2026-11-29 00:00:00.000000

Creates the FHIR R4 AuditEvent tables (see AuditEventModel's docstring): `audit_event` with
`content` and its search columns, the index child tables `audit_event_token`,
`audit_event_string`, `audit_event_reference` and `audit_event_policy`, the
`audit_event_action` and `audit_event_outcome` enums and the `audit_event_pub_seq` sequence
(public ids from 340000). AuditEvent is a new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "f8c1e5a3b796"
down_revision: str | None = "e7b0d4f2a685"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ACTION = ("C", "R", "U", "D", "E")
_OUTCOME = ("0", "4", "8", "12")


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _child_table(name: str, *columns: sa.Column) -> None:
    """An index child table: its own id, the parent's internal id, and the given columns."""
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "audit_event_pk",
            sa.BigInteger(),
            sa.ForeignKey("audit_event.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_audit_event_pk", name, ["audit_event_pk"])


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*_ACTION, name="audit_event_action").create(bind, checkfirst=True)
    postgresql.ENUM(*_OUTCOME, name="audit_event_outcome").create(bind, checkfirst=True)
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS audit_event_pub_seq START WITH 340000 INCREMENT BY 1"
    )

    op.create_table(
        "audit_event",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "audit_event_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('audit_event_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "action",
            postgresql.ENUM(*_ACTION, name="audit_event_action", create_type=False),
            nullable=True,
        ),
        sa.Column(
            "outcome",
            postgresql.ENUM(*_OUTCOME, name="audit_event_outcome", create_type=False),
            nullable=True,
        ),
        _timestamp("recorded"),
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
    op.create_index("ix_audit_event_id", "audit_event", ["id"])
    op.create_index(
        "ix_audit_event_audit_event_id",
        "audit_event",
        ["audit_event_id"],
        unique=True,
    )
    for column in ("recorded", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_audit_event_{column}", "audit_event", [column])

    _child_table(
        "audit_event_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_audit_event_token_param_code", "audit_event_token", ["param", "code"]
    )

    _child_table(
        "audit_event_string",
        _string("param", nullable=False),
        _string("value"),
        _string("value_norm"),
    )
    # text_pattern_ops: lets the default `value_norm LIKE 'value%'` use the index.
    op.create_index(
        "ix_audit_event_string_param_norm",
        "audit_event_string",
        ["param", "value_norm"],
        postgresql_ops={"value_norm": "text_pattern_ops"},
    )

    _child_table(
        "audit_event_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        sa.Column("reference_id", sa.BigInteger(), nullable=True),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_audit_event_reference_param_type_id",
        "audit_event_reference",
        ["param", "reference_type", "reference_id"],
    )

    _child_table("audit_event_policy", _string("uri"))
    op.create_index("ix_audit_event_policy_uri", "audit_event_policy", ["uri"])


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
