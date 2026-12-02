"""organization_affiliation: new resource - whole resource in `content` JSONB plus its search index

Revision ID: c5a8d2f0e473
Revises: b4f7c1e9d362
Create Date: 2026-12-02 00:00:00.000000

Creates the FHIR R4 OrganizationAffiliation tables (see OrganizationAffiliationModel's
docstring): `organization_affiliation` with `content` and its search columns, the index child
tables `organization_affiliation_identifier`, `_telecom`, `_token` and `_reference` (whose parent
column is `affiliation_pk`, to stay under Postgres's identifier length limit) and the
`organization_affiliation_pub_seq` sequence (public ids from 870000). OrganizationAffiliation is
a new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c5a8d2f0e473"
down_revision: str | None = "b4f7c1e9d362"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REFERENCE_PREFIXES = ("organization", "participating_organization")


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
            "affiliation_pk",
            sa.BigInteger(),
            sa.ForeignKey("organization_affiliation.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_affiliation_pk", name, ["affiliation_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS organization_affiliation_pub_seq "
        "START WITH 870000 INCREMENT BY 1"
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
        "organization_affiliation",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "organization_affiliation_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('organization_affiliation_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=True),
        _timestamp("period_start"),
        _timestamp("period_end"),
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
    op.create_index(
        "ix_organization_affiliation_id", "organization_affiliation", ["id"]
    )
    op.create_index(
        "ix_organization_affiliation_organization_affiliation_id",
        "organization_affiliation",
        ["organization_affiliation_id"],
        unique=True,
    )
    for column in ("tenant_id", "created_at", "updated_at"):
        op.create_index(
            f"ix_organization_affiliation_{column}",
            "organization_affiliation",
            [column],
        )
    op.create_index(
        "ix_organization_affiliation_period",
        "organization_affiliation",
        ["period_start", "period_end"],
    )
    op.create_index(
        "ix_organization_affiliation_organization_type_id",
        "organization_affiliation",
        ["organization_type", "organization_id"],
    )
    op.create_index(
        "ix_organization_affiliation_participating_type_id",
        "organization_affiliation",
        ["participating_organization_type", "participating_organization_id"],
    )

    _child_table(
        "organization_affiliation_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_organization_affiliation_identifier_value",
        "organization_affiliation_identifier",
        ["value"],
    )

    _child_table(
        "organization_affiliation_telecom",
        _string("system"),
        _string("value"),
        _string("use"),
    )
    op.create_index(
        "ix_organization_affiliation_telecom_value",
        "organization_affiliation_telecom",
        ["value"],
    )

    _child_table(
        "organization_affiliation_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_organization_affiliation_token_param_code",
        "organization_affiliation_token",
        ["param", "code"],
    )

    _child_table(
        "organization_affiliation_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_organization_affiliation_reference_param_type_id",
        "organization_affiliation_reference",
        ["param", "reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
