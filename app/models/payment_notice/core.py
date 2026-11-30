from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin
from app.models.shared.resource_types import ANY_RESOURCE_TYPES

from .enums import PaymentNoticeStatus

payment_notice_id_seq = Sequence(
    "payment_notice_pub_seq", start=730000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters.
REQUEST_TYPES = ANY_RESOURCE_TYPES
RESPONSE_TYPES = ANY_RESOURCE_TYPES
PROVIDER_TYPES = ("Practitioner", "Organization", "PractitionerRole")


class PaymentNoticeModel(TenantAuditMixin, Base):
    """FHIR R4 PaymentNotice - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.payment_notice). Every other column and child
    table exists only because a FHIR R4 PaymentNotice search parameter filters on it
    (https://www.hl7.org/fhir/R4/paymentnotice.html#search) and is derived from `content` on
    every write by app.repository.payment_notice._indexer.

    Search parameter -> storage:
      status         -> status (enum `payment_notice_status`)
      created        -> created_start/_end (the half-open range the dateTime covers)
      request        -> request_reference/_type/_id + request_identifier_*
      response       -> response_reference/_type/_id + response_identifier_*
      provider       -> provider_reference/_type/_id + provider_identifier_*
      identifier     -> PaymentNoticeIdentifier
      payment-status -> PaymentNoticePaymentStatus
      _id            -> payment_notice_id;  _lastUpdated -> updated_at/created_at

    R4 defines no search parameter for `payment`, `paymentDate`, `payee`, `recipient` or
    `amount`; they live only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "payment_notice"
    __table_args__ = (
        Index("ix_payment_notice_created", "created_start", "created_end"),
        Index("ix_payment_notice_request_type_id", "request_type", "request_id"),
        Index("ix_payment_notice_response_type_id", "response_type", "response_id"),
        Index("ix_payment_notice_provider_type_id", "provider_type", "provider_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    payment_notice_id = Column(
        BigInteger,
        payment_notice_id_seq,
        server_default=payment_notice_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            PaymentNoticeStatus,
            name="payment_notice_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    # not `created_at` (the row's own audit column): the resource's `created` element
    created_start = Column(DateTime(timezone=True), nullable=True)
    created_end = Column(DateTime(timezone=True), nullable=True)

    # request (0..1)
    request_reference = Column(String, nullable=True)
    request_type = Column(String, nullable=True)
    request_id = Column(BigInteger, nullable=True)
    request_identifier_system = Column(String, nullable=True)
    request_identifier_value = Column(String, nullable=True)

    # response (0..1)
    response_reference = Column(String, nullable=True)
    response_type = Column(String, nullable=True)
    response_id = Column(BigInteger, nullable=True)
    response_identifier_system = Column(String, nullable=True)
    response_identifier_value = Column(String, nullable=True)

    # provider (0..1)
    provider_reference = Column(String, nullable=True)
    provider_type = Column(String, nullable=True)
    provider_id = Column(BigInteger, nullable=True)
    provider_identifier_system = Column(String, nullable=True)
    provider_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "PaymentNoticeIdentifier",
        back_populates="payment_notice",
        cascade="all, delete-orphan",
    )
    payment_statuses = relationship(
        "PaymentNoticePaymentStatus",
        back_populates="payment_notice",
        cascade="all, delete-orphan",
    )
