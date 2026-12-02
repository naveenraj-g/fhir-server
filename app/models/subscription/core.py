from sqlalchemy import BigInteger, Column, Enum, Index, Sequence, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import SubscriptionChannelType, SubscriptionStatus

subscription_id_seq = Sequence(
    "subscription_pub_seq", start=910000, increment=1, metadata=Base.metadata
)


class SubscriptionModel(TenantAuditMixin, Base):
    """FHIR R4 Subscription - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.subscription). Every other column and child
    table exists only because a FHIR R4 Subscription search parameter filters on it
    (https://www.hl7.org/fhir/R4/subscription.html#search) and is derived from `content` on
    every write by app.repository.subscription._indexer.

    Search parameter -> storage:
      status   -> status (enum `subscription_status`)
      type     -> channel_type (enum `subscription_channel_type`; `channel.type`)
      criteria -> criteria / criteria_norm (as written and normalized)
      payload  -> payload (`channel.payload`, a plain code: the mime type, held as a string)
      url      -> channel_endpoint (`channel.endpoint`, a uri)
      contact  -> SubscriptionContact
      _id -> subscription_id;  _lastUpdated -> updated_at/created_at

    `end`, `reason`, `error`, `channel.header` and `extension` have no search parameter and live
    only in `content`. **`channel.header` may carry credentials (`Authorization: Bearer ...`):
    it is stored and served as sent, like every other element.**

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "subscription"
    __table_args__ = (Index("ix_subscription_criteria_norm", "criteria_norm"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    subscription_id = Column(
        BigInteger,
        subscription_id_seq,
        server_default=subscription_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            SubscriptionStatus,
            name="subscription_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    channel_type = Column(
        Enum(
            SubscriptionChannelType,
            name="subscription_channel_type",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    criteria = Column(Text, nullable=True)
    criteria_norm = Column(Text, nullable=True)
    payload = Column(String, nullable=True)
    channel_endpoint = Column(String, nullable=True, index=True)

    contacts = relationship(
        "SubscriptionContact",
        back_populates="subscription",
        cascade="all, delete-orphan",
    )
