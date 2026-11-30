from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import PaymentReconciliationOutcome, PaymentReconciliationStatus

payment_reconciliation_id_seq = Sequence(
    "payment_reconciliation_pub_seq",
    start=740000,
    increment=1,
    metadata=Base.metadata,
)

# R4 targets of the reference search parameters.
PAYMENT_ISSUER_TYPES = ("Organization",)
REQUEST_TYPES = ("Task",)
REQUESTOR_TYPES = ("Practitioner", "Organization", "PractitionerRole")


class PaymentReconciliationModel(TenantAuditMixin, Base):
    """FHIR R4 PaymentReconciliation - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.payment_reconciliation). Every other column and
    child table exists only because a FHIR R4 PaymentReconciliation search parameter filters on
    it (https://www.hl7.org/fhir/R4/paymentreconciliation.html#search) and is derived from
    `content` on every write by app.repository.payment_reconciliation._indexer.

    Search parameter -> storage:
      status         -> status (enum `payment_reconciliation_status`)
      outcome        -> outcome (enum `payment_reconciliation_outcome`)
      disposition    -> disposition / disposition_norm
      created        -> created_start/_end (the half-open range the dateTime covers)
      payment-issuer -> payment_issuer_reference/_type/_id + payment_issuer_identifier_*
      request        -> request_reference/_type/_id + request_identifier_*
      requestor      -> requestor_reference/_type/_id + requestor_identifier_*
      identifier     -> PaymentReconciliationIdentifier
      _id            -> payment_reconciliation_id;  _lastUpdated -> updated_at/created_at

    R4 defines no search parameter for `period`, `paymentDate`, `paymentAmount`,
    `paymentIdentifier`, `detail`, `formCode` or `processNote`; they live only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "payment_reconciliation"
    __table_args__ = (
        Index("ix_payment_reconciliation_created", "created_start", "created_end"),
        Index(
            "ix_payment_reconciliation_disposition_norm",
            "disposition_norm",
            postgresql_ops={"disposition_norm": "text_pattern_ops"},
        ),
        Index(
            "ix_payment_reconciliation_payment_issuer_type_id",
            "payment_issuer_type",
            "payment_issuer_id",
        ),
        Index(
            "ix_payment_reconciliation_request_type_id",
            "request_type",
            "request_id",
        ),
        Index(
            "ix_payment_reconciliation_requestor_type_id",
            "requestor_type",
            "requestor_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    payment_reconciliation_id = Column(
        BigInteger,
        payment_reconciliation_id_seq,
        server_default=payment_reconciliation_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            PaymentReconciliationStatus,
            name="payment_reconciliation_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    outcome = Column(
        Enum(
            PaymentReconciliationOutcome,
            name="payment_reconciliation_outcome",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
    )
    disposition = Column(String, nullable=True)
    disposition_norm = Column(String, nullable=True)
    # not `created_at` (the row's own audit column): the resource's `created` element
    created_start = Column(DateTime(timezone=True), nullable=True)
    created_end = Column(DateTime(timezone=True), nullable=True)

    # paymentIssuer (0..1)
    payment_issuer_reference = Column(String, nullable=True)
    payment_issuer_type = Column(String, nullable=True)
    payment_issuer_id = Column(BigInteger, nullable=True)
    payment_issuer_identifier_system = Column(String, nullable=True)
    payment_issuer_identifier_value = Column(String, nullable=True)

    # request (0..1)
    request_reference = Column(String, nullable=True)
    request_type = Column(String, nullable=True)
    request_id = Column(BigInteger, nullable=True)
    request_identifier_system = Column(String, nullable=True)
    request_identifier_value = Column(String, nullable=True)

    # requestor (0..1)
    requestor_reference = Column(String, nullable=True)
    requestor_type = Column(String, nullable=True)
    requestor_id = Column(BigInteger, nullable=True)
    requestor_identifier_system = Column(String, nullable=True)
    requestor_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "PaymentReconciliationIdentifier",
        back_populates="reconciliation",
        cascade="all, delete-orphan",
    )
