"""composition: new resource - whole resource in `content` JSONB plus its search index

Revision ID: d6a9c3e1f574
Revises: c5f8b2d0e463
Create Date: 2026-11-29 00:00:00.000000

Creates the FHIR R4 Composition tables (see CompositionModel's docstring): `composition` with
`content` and its search columns, the index child tables `composition_identifier`,
`composition_token`, `composition_reference`, `composition_event` and `composition_relates_to`,
the `composition_status` and `composition_confidentiality` enums and the `composition_pub_seq`
sequence (public ids from 650000). Composition is a new resource, so there is no old data to
convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "d6a9c3e1f574"
down_revision: str | None = "c5f8b2d0e463"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = ("preliminary", "final", "amended", "entered-in-error")
_CONFIDENTIALITY = ("U", "L", "M", "N", "R", "V")
_REFERENCE_PREFIXES = ("subject", "encounter")


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _bigint(name: str) -> sa.Column:
    return sa.Column(name, sa.BigInteger(), nullable=True)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def _reference() -> list[sa.Column]:
    """The `reference_*` columns of an index row that holds one Reference."""
    return [
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    ]


def _child_table(name: str, *columns: sa.Column) -> None:
    """An index child table: its own id, the parent's internal id, and the given columns."""
    op.create_table(
        name,
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "composition_pk",
            sa.BigInteger(),
            sa.ForeignKey("composition.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_composition_pk", name, ["composition_pk"])


def upgrade() -> None:
    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="composition_status").create(bind, checkfirst=True)
    postgresql.ENUM(*_CONFIDENTIALITY, name="composition_confidentiality").create(
        bind, checkfirst=True
    )
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS composition_pub_seq START WITH 650000 INCREMENT BY 1"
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
        "composition",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "composition_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('composition_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="composition_status", create_type=False),
            nullable=True,
        ),
        sa.Column(
            "confidentiality",
            postgresql.ENUM(
                *_CONFIDENTIALITY,
                name="composition_confidentiality",
                create_type=False,
            ),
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
    op.create_index("ix_composition_id", "composition", ["id"])
    op.create_index(
        "ix_composition_composition_id", "composition", ["composition_id"], unique=True
    )
    for column in ("status", "encounter_id", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_composition_{column}", "composition", [column])
    op.create_index("ix_composition_date", "composition", ["date_start", "date_end"])
    op.create_index(
        "ix_composition_subject_type_id", "composition", ["subject_type", "subject_id"]
    )
    # text_pattern_ops: lets the default `title_norm LIKE 'value%'` use the index.
    op.create_index(
        "ix_composition_title_norm",
        "composition",
        ["title_norm"],
        postgresql_ops={"title_norm": "text_pattern_ops"},
    )

    _child_table(
        "composition_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_composition_identifier_value", "composition_identifier", ["value"]
    )

    _child_table(
        "composition_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_composition_token_param_code", "composition_token", ["param", "code"]
    )

    _child_table(
        "composition_reference", _string("param", nullable=False), *_reference()
    )
    op.create_index(
        "ix_composition_reference_param_type_id",
        "composition_reference",
        ["param", "reference_type", "reference_id"],
    )

    _child_table(
        "composition_event", _timestamp("period_start"), _timestamp("period_end")
    )
    op.create_index(
        "ix_composition_event_period",
        "composition_event",
        ["period_start", "period_end"],
    )

    _child_table(
        "composition_relates_to",
        _string("identifier_system"),
        _string("identifier_value"),
        _string("identifier_type_system"),
        _string("identifier_type_code"),
        _string("identifier_type_text_norm"),
        _string("identifier_type_display_norm"),
        *_reference(),
    )
    op.create_index(
        "ix_composition_relates_to_identifier_value",
        "composition_relates_to",
        ["identifier_value"],
    )
    op.create_index(
        "ix_composition_relates_to_type_id",
        "composition_relates_to",
        ["reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
