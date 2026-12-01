from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import VisionPrescriptionStatus

vision_prescription_id_seq = Sequence(
    "vision_prescription_pub_seq", start=840000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters, each held on the row. The elements allow only
# these, though R4's `patient` parameter also lists Group and `encounter` EpisodeOfCare.
PATIENT_TYPES = ("Patient",)
ENCOUNTER_TYPES = ("Encounter",)
PRESCRIBER_TYPES = ("Practitioner", "PractitionerRole")


class VisionPrescriptionModel(TenantAuditMixin, Base):
    """FHIR R4 VisionPrescription - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.vision_prescription). Every other column and
    child table exists only because a FHIR R4 VisionPrescription search parameter filters on it
    (https://www.hl7.org/fhir/R4/visionprescription.html#search) and is derived from `content`
    on every write by app.repository.vision_prescription._indexer.

    Search parameter -> storage:
      status           -> status (enum `vision_prescription_status`)
      datewritten      -> date_start/_end (the half-open range `dateWritten` covers)
      patient          -> patient_reference/_type/_id + patient_identifier_*
      encounter        -> encounter_*;  prescriber -> prescriber_*
      identifier       -> VisionPrescriptionIdentifier
      _id              -> vision_prescription_id;  _lastUpdated -> updated_at/created_at

    Everything without a parameter (`created`, `lensSpecification`) lives only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "vision_prescription"
    __table_args__ = (
        Index("ix_vision_prescription_date", "date_start", "date_end"),
        Index("ix_vision_prescription_patient_type_id", "patient_type", "patient_id"),
        Index(
            "ix_vision_prescription_encounter_type_id", "encounter_type", "encounter_id"
        ),
        Index(
            "ix_vision_prescription_prescriber_type_id",
            "prescriber_type",
            "prescriber_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    vision_prescription_id = Column(
        BigInteger,
        vision_prescription_id_seq,
        server_default=vision_prescription_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            VisionPrescriptionStatus,
            name="vision_prescription_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    date_start = Column(DateTime(timezone=True), nullable=True)
    date_end = Column(DateTime(timezone=True), nullable=True)

    # patient (1..1)
    patient_reference = Column(String, nullable=True)
    patient_type = Column(String, nullable=True)
    patient_id = Column(BigInteger, nullable=True)
    patient_identifier_system = Column(String, nullable=True)
    patient_identifier_value = Column(String, nullable=True)

    # encounter (0..1)
    encounter_reference = Column(String, nullable=True)
    encounter_type = Column(String, nullable=True)
    encounter_id = Column(BigInteger, nullable=True)
    encounter_identifier_system = Column(String, nullable=True)
    encounter_identifier_value = Column(String, nullable=True)

    # prescriber (1..1)
    prescriber_reference = Column(String, nullable=True)
    prescriber_type = Column(String, nullable=True)
    prescriber_id = Column(BigInteger, nullable=True)
    prescriber_identifier_system = Column(String, nullable=True)
    prescriber_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "VisionPrescriptionIdentifier",
        back_populates="vision_prescription",
        cascade="all, delete-orphan",
    )
