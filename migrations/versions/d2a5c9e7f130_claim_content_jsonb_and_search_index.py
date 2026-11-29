"""claim: new resource - whole resource in `content` JSONB plus its search index

Revision ID: d2a5c9e7f130
Revises: c1f4b8d6e029
Create Date: 2026-11-29 00:00:00.000000

Creates the FHIR R4 Claim tables (see ClaimModel's docstring): `claim` with `content` and its
search columns, the index child tables `claim_identifier`, `claim_token` and `claim_reference`,
the `claim_status` and `claim_use` enums and the `claim_pub_seq` sequence (public ids from
170000). Claim is a new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d2a5c9e7f130"
down_revision: str | None = "c1f4b8d6e029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = ("active", "cancelled", "draft", "entered-in-error")
_USE = ("claim", "preauthorization", "predetermination")
_REFERENCE_PREFIXES = (
    "patient",
    "enterer",
    "provider",
    "insurer",
    "facility",
    "payee",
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
            "claim_pk", sa.BigInteger(), sa.ForeignKey("claim.id"), nullable=False
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_claim_pk", name, ["claim_pk"])


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="claim_status").create(bind, checkfirst=True)
    postgresql.ENUM(*_USE, name="claim_use").create(bind, checkfirst=True)
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS claim_pub_seq START WITH 170000 INCREMENT BY 1"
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
        "claim",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "claim_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('claim_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="claim_status", create_type=False),
            nullable=True,
        ),
        sa.Column(
            "use",
            postgresql.ENUM(*_USE, name="claim_use", create_type=False),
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
    op.create_index("ix_claim_id", "claim", ["id"])
    op.create_index("ix_claim_claim_id", "claim", ["claim_id"], unique=True)
    for column in ("status", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_claim_{column}", "claim", [column])
    op.create_index("ix_claim_created", "claim", ["created_start", "created_end"])
    for prefix in _REFERENCE_PREFIXES:
        op.create_index(
            f"ix_claim_{prefix}_type_id",
            "claim",
            [f"{prefix}_type", f"{prefix}_id"],
        )

    _child_table(
        "claim_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index("ix_claim_identifier_value", "claim_identifier", ["value"])

    _child_table(
        "claim_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index("ix_claim_token_param_code", "claim_token", ["param", "code"])

    _child_table(
        "claim_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_claim_reference_param_type_id",
        "claim_reference",
        ["param", "reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
