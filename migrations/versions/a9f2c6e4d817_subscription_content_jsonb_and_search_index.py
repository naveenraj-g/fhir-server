"""subscription: new resource - whole resource in `content` JSONB plus its search index

Revision ID: a9f2c6e4d817
Revises: f8d1a5c3b706
Create Date: 2026-12-02 00:00:00.000000

Creates the FHIR R4 Subscription tables (see SubscriptionModel's docstring): `subscription` with
`content` and its search columns, the index child table `subscription_contact`, the
`subscription_status` and `subscription_channel_type` enums and the `subscription_pub_seq`
sequence (public ids from 910000). Subscription is a new resource, so there is no old data to
convert.

downgrade: not supported, like every other resource migration - restore from a backup taken
before upgrading.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "a9f2c6e4d817"
down_revision: str | None = "f8d1a5c3b706"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATUS = ("requested", "active", "error", "off")
_CHANNEL_TYPE = ("rest-hook", "websocket", "email", "sms", "message")


def _string(name: str, nullable: bool = True) -> sa.Column:
    return sa.Column(name, sa.String(), nullable=nullable)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def upgrade() -> None:
    op.execute(
        "CREATE SEQUENCE IF NOT EXISTS subscription_pub_seq START WITH 910000 INCREMENT BY 1"
    )

    bind = op.get_bind()
    postgresql.ENUM(*_STATUS, name="subscription_status").create(bind, checkfirst=True)
    postgresql.ENUM(*_CHANNEL_TYPE, name="subscription_channel_type").create(
        bind, checkfirst=True
    )

    op.create_table(
        "subscription",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "subscription_id",
            sa.BigInteger(),
            server_default=sa.text("nextval('subscription_pub_seq')"),
            nullable=False,
        ),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(*_STATUS, name="subscription_status", create_type=False),
            nullable=True,
        ),
        sa.Column(
            "channel_type",
            postgresql.ENUM(
                *_CHANNEL_TYPE, name="subscription_channel_type", create_type=False
            ),
            nullable=True,
        ),
        sa.Column("criteria", sa.Text(), nullable=True),
        sa.Column("criteria_norm", sa.Text(), nullable=True),
        _string("payload"),
        _string("channel_endpoint"),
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
    op.create_index("ix_subscription_id", "subscription", ["id"])
    op.create_index(
        "ix_subscription_subscription_id",
        "subscription",
        ["subscription_id"],
        unique=True,
    )
    for column in (
        "status",
        "channel_type",
        "channel_endpoint",
        "tenant_id",
        "created_at",
        "updated_at",
    ):
        op.create_index(f"ix_subscription_{column}", "subscription", [column])
    op.create_index("ix_subscription_criteria_norm", "subscription", ["criteria_norm"])

    op.create_table(
        "subscription_contact",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column(
            "subscription_pk",
            sa.BigInteger(),
            sa.ForeignKey("subscription.id"),
            nullable=False,
        ),
        _string("system"),
        _string("value"),
        _string("use"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_subscription_contact_subscription_pk",
        "subscription_contact",
        ["subscription_pk"],
    )
    op.create_index("ix_subscription_contact_value", "subscription_contact", ["value"])


def downgrade() -> None:
    raise NotImplementedError(
        "Downgrade is not supported - restore from a backup taken before upgrading."
    )
