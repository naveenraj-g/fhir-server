from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import SupplyRequestStatus

supply_request_id_seq = Sequence(
    "supply_request_pub_seq", start=810000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters held on the row (`subject` is `deliverTo`) ...
REQUESTER_TYPES = (
    "Practitioner",
    "Organization",
    "Device",
    "Patient",
    "PractitionerRole",
    "RelatedPerson",
)
SUBJECT_TYPES = ("Organization", "Patient", "Location")
# ... and of the repeating one, held in SupplyRequestReference rows.
REFERENCE_TYPES = {"supplier": ("Organization", "HealthcareService")}
# search parameter -> element it reads
REFERENCE_PARAMS = {"supplier": "supplier"}


class SupplyRequestModel(TenantAuditMixin, Base):
    """FHIR R4 SupplyRequest - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.supply_request). Every other column and child
    table exists only because a FHIR R4 SupplyRequest search parameter filters on it
    (https://www.hl7.org/fhir/R4/supplyrequest.html#search) and is derived from `content` on
    every write by app.repository.supply_request._indexer.

    Search parameter -> storage:
      status           -> status (enum `supply_request_status`)
      date             -> authored_start/_end (the half-open range `authoredOn` covers)
      requester        -> requester_reference/_type/_id + requester_identifier_*
      subject          -> deliver_to_* (R4's `subject` reads `deliverTo`)
      identifier       -> SupplyRequestIdentifier
      category         -> SupplyRequestToken
      supplier         -> SupplyRequestReference
      _id              -> supply_request_id;  _lastUpdated -> updated_at/created_at

    Everything without a parameter (`priority`, `item[x]`, `quantity`, `parameter`,
    `occurrence[x]`, `reasonCode`, `reasonReference`, `deliverFrom`) lives only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "supply_request"
    __table_args__ = (
        Index("ix_supply_request_authored", "authored_start", "authored_end"),
        Index("ix_supply_request_requester_type_id", "requester_type", "requester_id"),
        Index(
            "ix_supply_request_deliver_to_type_id", "deliver_to_type", "deliver_to_id"
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    supply_request_id = Column(
        BigInteger,
        supply_request_id_seq,
        server_default=supply_request_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            SupplyRequestStatus,
            name="supply_request_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    authored_start = Column(DateTime(timezone=True), nullable=True)
    authored_end = Column(DateTime(timezone=True), nullable=True)

    # requester (0..1)
    requester_reference = Column(String, nullable=True)
    requester_type = Column(String, nullable=True)
    requester_id = Column(BigInteger, nullable=True)
    requester_identifier_system = Column(String, nullable=True)
    requester_identifier_value = Column(String, nullable=True)

    # deliverTo (0..1)
    deliver_to_reference = Column(String, nullable=True)
    deliver_to_type = Column(String, nullable=True)
    deliver_to_id = Column(BigInteger, nullable=True)
    deliver_to_identifier_system = Column(String, nullable=True)
    deliver_to_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "SupplyRequestIdentifier",
        back_populates="supply_request",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "SupplyRequestToken",
        back_populates="supply_request",
        cascade="all, delete-orphan",
    )
    references = relationship(
        "SupplyRequestReference",
        back_populates="supply_request",
        cascade="all, delete-orphan",
    )
