from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Enum,
    Index,
    Numeric,
    Sequence,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import InvoiceStatus

invoice_id_seq = Sequence(
    "invoice_pub_seq", start=210000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters.
SUBJECT_TYPES = ("Group", "Patient")
RECIPIENT_TYPES = ("Organization", "Patient", "RelatedPerson")
ISSUER_TYPES = ("Organization",)
ACCOUNT_TYPES = ("Account",)
ACTOR_TYPES = (
    "Practitioner",
    "Organization",
    "Device",
    "Patient",
    "PractitionerRole",
    "RelatedPerson",
)

# The code system `totalnet` / `totalgross` match a Money's currency under.
CURRENCY_SYSTEM = "urn:iso:std:iso:4217"


class InvoiceModel(TenantAuditMixin, Base):
    """FHIR R4 Invoice - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.invoice). Every other column and child table
    exists only because a FHIR R4 Invoice search parameter filters on it
    (https://www.hl7.org/fhir/R4/invoice.html#search) and is derived from `content` on every
    write by app.repository.invoice._indexer.

    Search parameter -> storage:
      status                  -> status (enum `invoice_status`)
      date                    -> date_start/_end (the half-open range the dateTime covers)
      totalnet                -> total_net_value/_system/_code (the Money's amount and currency)
      totalgross              -> total_gross_value/_system/_code
      subject, patient        -> subject_reference/_type/_id + subject_identifier_*
                                 (`patient` is `subject` narrowed to Patients)
      recipient               -> recipient_*;  issuer -> issuer_*;  account -> account_*
      identifier              -> InvoiceIdentifier
      type, participant-role  -> InvoiceToken (one shared table, told apart by `param`)
      participant             -> InvoiceParticipant
      _id                     -> invoice_id;  _lastUpdated -> updated_at/created_at

    Everything without a parameter (`cancelledReason`, `lineItem`, `totalPriceComponent`,
    `paymentTerms`, `note`) lives only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "invoice"
    __table_args__ = (
        Index("ix_invoice_date", "date_start", "date_end"),
        Index("ix_invoice_subject_type_id", "subject_type", "subject_id"),
        Index("ix_invoice_recipient_type_id", "recipient_type", "recipient_id"),
        Index("ix_invoice_issuer_type_id", "issuer_type", "issuer_id"),
        Index("ix_invoice_account_type_id", "account_type", "account_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    invoice_id = Column(
        BigInteger,
        invoice_id_seq,
        server_default=invoice_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            InvoiceStatus,
            name="invoice_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    date_start = Column(DateTime(timezone=True), nullable=True)
    date_end = Column(DateTime(timezone=True), nullable=True)
    total_net_value = Column(Numeric, nullable=True)
    total_net_system = Column(String, nullable=True)
    total_net_code = Column(String, nullable=True)
    total_gross_value = Column(Numeric, nullable=True)
    total_gross_system = Column(String, nullable=True)
    total_gross_code = Column(String, nullable=True)

    # subject (0..1)
    subject_reference = Column(String, nullable=True)
    subject_type = Column(String, nullable=True)
    subject_id = Column(BigInteger, nullable=True)
    subject_identifier_system = Column(String, nullable=True)
    subject_identifier_value = Column(String, nullable=True)

    # recipient (0..1)
    recipient_reference = Column(String, nullable=True)
    recipient_type = Column(String, nullable=True)
    recipient_id = Column(BigInteger, nullable=True)
    recipient_identifier_system = Column(String, nullable=True)
    recipient_identifier_value = Column(String, nullable=True)

    # issuer (0..1)
    issuer_reference = Column(String, nullable=True)
    issuer_type = Column(String, nullable=True)
    issuer_id = Column(BigInteger, nullable=True)
    issuer_identifier_system = Column(String, nullable=True)
    issuer_identifier_value = Column(String, nullable=True)

    # account (0..1)
    account_reference = Column(String, nullable=True)
    account_type = Column(String, nullable=True)
    account_id = Column(BigInteger, nullable=True)
    account_identifier_system = Column(String, nullable=True)
    account_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "InvoiceIdentifier", back_populates="invoice", cascade="all, delete-orphan"
    )
    tokens = relationship(
        "InvoiceToken", back_populates="invoice", cascade="all, delete-orphan"
    )
    participants = relationship(
        "InvoiceParticipant", back_populates="invoice", cascade="all, delete-orphan"
    )
