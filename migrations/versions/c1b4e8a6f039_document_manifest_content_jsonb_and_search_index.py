"""document_manifest: new resource - whole resource in `content` JSONB plus its search index

Revision ID: c1b4e8a6f039
Revises: b0a3d7f5e928
Create Date: 2026-12-02 00:00:00.000000

Creates the FHIR R4 DocumentManifest tables (see DocumentManifestModel's docstring):
`document_manifest` with `content` and its search columns, the index child tables
`document_manifest_identifier`, `document_manifest_token` and `document_manifest_reference`, the
`document_manifest_status` enum and the `document_manifest_pub_seq` sequence (public ids from
930000). DocumentManifest is a new resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c1b4e8a6f039"
down_revision: str | None = "b0a3d7f5e928"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = ("current", "superseded", "entered-in-error")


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
            "document_manifest_pk",
            sa.BigInteger(),
            sa.ForeignKey("document_manifest.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_document_manifest_pk", name, ["document_manifest_pk"])


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS document_manifest_pub_seq START WITH 930000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="document_manifest_status").create(
        bind, checkfirst=True
    )

    op.create_table(
        "document_manifest",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "document_manifest_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('document_manifest_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(
                *_STATUS, name="document_manifest_status", create_type=False
            ),
            nullable=True,
        ),
        _timestamp("created_start"),
        _timestamp("created_end"),
        _string("description"),
        _string("description_norm"),
        _string("source"),
        _string("subject_reference"),
        _string("subject_type"),
        _bigint("subject_id"),
        _string("subject_identifier_system"),
        _string("subject_identifier_value"),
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
    op.create_index("ix_document_manifest_id", "document_manifest", ["id"])
    op.create_index(
        "ix_document_manifest_document_manifest_id",
        "document_manifest",
        ["document_manifest_id"],
        unique=True,
    )
    for column in ("status", "source", "tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_document_manifest_{column}", "document_manifest", [column])
    op.create_index(
        "ix_document_manifest_created",
        "document_manifest",
        ["created_start", "created_end"],
    )
    op.create_index(
        "ix_document_manifest_subject_type_id",
        "document_manifest",
        ["subject_type", "subject_id"],
    )
    op.create_index(
        "ix_document_manifest_description_norm",
        "document_manifest",
        ["description_norm"],
        postgresql_ops={"description_norm": "text_pattern_ops"},
    )

    _child_table(
        "document_manifest_identifier",
        _string("param", nullable=False),
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index(
        "ix_document_manifest_identifier_value",
        "document_manifest_identifier",
        ["value"],
    )

    _child_table(
        "document_manifest_token",
        _string("param", nullable=False),
        _string("system"),
        _string("code"),
        _string("display_norm"),
        _string("text_norm"),
    )
    op.create_index(
        "ix_document_manifest_token_param_code",
        "document_manifest_token",
        ["param", "code"],
    )

    _child_table(
        "document_manifest_reference",
        _string("param", nullable=False),
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_document_manifest_reference_param_type_id",
        "document_manifest_reference",
        ["param", "reference_type", "reference_id"],
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
