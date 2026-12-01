from sqlalchemy import BigInteger, Column, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

body_structure_id_seq = Sequence(
    "body_structure_pub_seq", start=850000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameter.
PATIENT_TYPES = ("Patient",)


class BodyStructureModel(TenantAuditMixin, Base):
    """FHIR R4 BodyStructure - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.body_structure). Every other column and child
    table exists only because a FHIR R4 BodyStructure search parameter filters on it
    (https://www.hl7.org/fhir/R4/bodystructure.html#search) and is derived from `content` on
    every write by app.repository.body_structure._indexer.

    Search parameter -> storage:
      patient    -> patient_reference/_type/_id + patient_identifier_*
      identifier -> BodyStructureIdentifier
      location   -> BodyStructureToken (param `location`)
      morphology -> BodyStructureToken (param `morphology`)
      _id        -> body_structure_id;  _lastUpdated -> updated_at/created_at

    Everything without a parameter (`active`, `locationQualifier`, `description`, `image`) lives
    only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "body_structure"
    __table_args__ = (
        Index("ix_body_structure_patient_type_id", "patient_type", "patient_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    body_structure_id = Column(
        BigInteger,
        body_structure_id_seq,
        server_default=body_structure_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    # patient (1..1)
    patient_reference = Column(String, nullable=True)
    patient_type = Column(String, nullable=True)
    patient_id = Column(BigInteger, nullable=True)
    patient_identifier_system = Column(String, nullable=True)
    patient_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "BodyStructureIdentifier",
        back_populates="body_structure",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "BodyStructureToken",
        back_populates="body_structure",
        cascade="all, delete-orphan",
    )
