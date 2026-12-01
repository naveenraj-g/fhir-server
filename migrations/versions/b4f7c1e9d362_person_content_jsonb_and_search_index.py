"""person: new resource - whole resource in `content` JSONB plus its search index

Revision ID: b4f7c1e9d362
Revises: a3e6b0d8c251
Create Date: 2026-12-01 00:00:00.000000

Creates the FHIR R4 Person tables (see PersonModel's docstring): `person` with `content` and its
search columns, the index child tables `person_identifier`, `person_name`, `person_telecom`,
`person_address` and `person_link`, and the `person_pub_seq` sequence (public ids from 860000).
The shared `address_use` and `administrative_gender` enums already exist. Person is a new
resource, so there is no old data to convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "b4f7c1e9d362"
down_revision: str | None = "a3e6b0d8c251"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_GENDER = ("male", "female", "other", "unknown")
_ADDRESS_USE = ("home", "work", "temp", "old", "billing")


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _strings(name: str) -> sa.Column:
    return sa.Column(name, postgresql.ARRAY(sa.String()), nullable=True)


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
            "person_pk",
            sa.BigInteger(),
            sa.ForeignKey("person.id"),
            nullable=False,
        ),
        *columns,
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(f"ix_{name}_person_pk", name, ["person_pk"])


def upgrade() -> None:
    bind = op.get_bind()
    gender = postgresql.ENUM(*_GENDER, name="administrative_gender", create_type=False)
    gender.create(bind, checkfirst=True)
    address_use = postgresql.ENUM(*_ADDRESS_USE, name="address_use", create_type=False)
    address_use.create(bind, checkfirst=True)
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS person_pub_seq START WITH 860000 INCREMENT BY 1"
    )

    op.create_table(
        "person",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "person_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('person_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("gender", gender, nullable=True),
        _timestamp("birth_date_start"),
        _timestamp("birth_date_end"),
        _string("organization_reference"),
        _string("organization_type"),
        _bigint("organization_id"),
        _string("organization_identifier_system"),
        _string("organization_identifier_value"),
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
    op.create_index("ix_person_id", "person", ["id"])
    op.create_index("ix_person_person_id", "person", ["person_id"], unique=True)
    for column in ("tenant_id", "created_at", "updated_at"):
        op.create_index(f"ix_person_{column}", "person", [column])
    op.create_index(
        "ix_person_birth_date", "person", ["birth_date_start", "birth_date_end"]
    )
    op.create_index(
        "ix_person_organization_type_id",
        "person",
        ["organization_type", "organization_id"],
    )

    _child_table(
        "person_identifier",
        _string("system"),
        _string("value"),
        _string("type_system"),
        _string("type_code"),
        _string("type_text_norm"),
        _string("type_display_norm"),
    )
    op.create_index("ix_person_identifier_value", "person_identifier", ["value"])

    _child_table(
        "person_name",
        _string("text"),
        _string("text_norm"),
        _string("family"),
        _string("family_norm"),
        _strings("given"),
        _strings("given_norm"),
        _strings("prefix"),
        _strings("prefix_norm"),
        _strings("suffix"),
        _strings("suffix_norm"),
        _string("phonetic"),
    )
    op.create_index("ix_person_name_family_norm", "person_name", ["family_norm"])

    _child_table("person_telecom", _string("system"), _string("value"), _string("use"))
    op.create_index("ix_person_telecom_value", "person_telecom", ["value"])

    parts = ("city", "district", "state", "postal_code", "country")
    _child_table(
        "person_address",
        sa.Column("use", address_use, nullable=True),
        _string("text"),
        _string("text_norm"),
        _strings("line"),
        _strings("line_norm"),
        *(_string(name) for part in parts for name in (part, f"{part}_norm")),
    )

    _child_table(
        "person_link",
        _string("reference_reference"),
        _string("reference_type"),
        _bigint("reference_id"),
        _string("reference_identifier_system"),
        _string("reference_identifier_value"),
    )
    op.create_index(
        "ix_person_link_type_id", "person_link", ["reference_type", "reference_id"]
    )


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
