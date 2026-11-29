from sqlalchemy import BigInteger, Column, DateTime, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin
from app.models.shared.resource_types import ANY_RESOURCE_TYPES

provenance_id_seq = Sequence(
    "provenance_pub_seq", start=270000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters. `target` and `entity.what` are Reference(Any)
# (the shared tuple: `is_any()` checks identity).
TARGET_TYPES = ANY_RESOURCE_TYPES
ENTITY_TYPES = ANY_RESOURCE_TYPES
AGENT_TYPES = (
    "Practitioner",
    "Organization",
    "Device",
    "Patient",
    "PractitionerRole",
    "RelatedPerson",
)
LOCATION_TYPES = ("Location",)


class ProvenanceModel(TenantAuditMixin, Base):
    """FHIR R4 Provenance - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.provenance). Every other column and child table
    exists only because a FHIR R4 Provenance search parameter filters on it
    (https://www.hl7.org/fhir/R4/provenance.html#search) and is derived from `content` on every
    write by app.repository.provenance._indexer.

    Search parameter -> storage:
      recorded        -> recorded (the instant)
      when            -> occurred_start/_end (`occurredDateTime`, the half-open range it covers;
                         R4's expression is `occurred as dateTime`, so an occurredPeriod is
                         stored but not searched)
      location        -> location_reference/_type/_id + location_identifier_* (0..1
                         Reference(Location))
      agent-role,
      agent-type,
      signature-type  -> ProvenanceToken (one shared table, told apart by `param`)
      target, patient,
      agent, entity   -> ProvenanceReference (one shared table; `patient` is `target` narrowed
                         to Patients)
      _id             -> provenance_id;  _lastUpdated -> updated_at/created_at

    `policy`, `reason`, `activity`, `agent.onBehalfOf`, `entity.role`, `entity.agent`, the
    signature bytes and `extension` live only in `content`. R4 gives Provenance no `identifier`.

    No `user_id`: a Provenance is a shared tenant-level entity. No DB-level CHECK or UNIQUE
    constraints."""

    __tablename__ = "provenance"
    __table_args__ = (
        Index("ix_provenance_occurred", "occurred_start", "occurred_end"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    provenance_id = Column(
        BigInteger,
        provenance_id_seq,
        server_default=provenance_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    recorded = Column(DateTime(timezone=True), nullable=True, index=True)
    occurred_start = Column(DateTime(timezone=True), nullable=True)
    occurred_end = Column(DateTime(timezone=True), nullable=True)

    # location (0..1 Reference(Location))
    location_reference = Column(String, nullable=True)
    location_type = Column(String, nullable=True)
    location_id = Column(BigInteger, nullable=True, index=True)
    location_identifier_system = Column(String, nullable=True)
    location_identifier_value = Column(String, nullable=True)

    tokens = relationship(
        "ProvenanceToken", back_populates="provenance", cascade="all, delete-orphan"
    )
    references = relationship(
        "ProvenanceReference",
        back_populates="provenance",
        cascade="all, delete-orphan",
    )
