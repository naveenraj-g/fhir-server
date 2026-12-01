from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import AdverseEventActuality

adverse_event_id_seq = Sequence(
    "adverse_event_pub_seq", start=830000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters held on the row ...
SUBJECT_TYPES = ("Practitioner", "Group", "Patient", "RelatedPerson")
LOCATION_TYPES = ("Location",)
RECORDER_TYPES = ("Practitioner", "Patient", "PractitionerRole", "RelatedPerson")
# ... and of the repeating ones, held in AdverseEventReference rows.
REFERENCE_TYPES = {
    "resultingcondition": ("Condition",),
    "study": ("ResearchStudy",),
    "substance": (
        "Immunization",
        "Device",
        "Medication",
        "Procedure",
        "Substance",
        "MedicationAdministration",
        "MedicationStatement",
    ),
}
# search parameter -> element it reads
REFERENCE_PARAMS = {
    "resultingcondition": "resultingCondition",
    "study": "study",
    "substance": "suspectEntity.instance",
}


class AdverseEventModel(TenantAuditMixin, Base):
    """FHIR R4 AdverseEvent - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.adverse_event). Every other column and child
    table exists only because a FHIR R4 AdverseEvent search parameter filters on it
    (https://www.hl7.org/fhir/R4/adverseevent.html#search) and is derived from `content` on
    every write by app.repository.adverse_event._indexer.

    Search parameter -> storage:
      actuality        -> actuality (enum `adverse_event_actuality`)
      date             -> date_start/_end (the half-open range `date` covers)
      subject          -> subject_reference/_type/_id + subject_identifier_*
      location         -> location_*;  recorder -> recorder_*
      category, event, seriousness, severity -> AdverseEventToken (told apart by `param`)
      resultingcondition, study, substance   -> AdverseEventReference (told apart by `param`)
      _id              -> adverse_event_id;  _lastUpdated -> updated_at/created_at

    R4 defines no `identifier` or `patient` parameter. Everything without a parameter
    (`identifier`, `encounter`, `detected`, `recordedDate`, `outcome`, `contributor`, the rest
    of `suspectEntity`, `subjectMedicalHistory`, `referenceDocument`) lives only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "adverse_event"
    __table_args__ = (
        Index("ix_adverse_event_date", "date_start", "date_end"),
        Index("ix_adverse_event_subject_type_id", "subject_type", "subject_id"),
        Index("ix_adverse_event_location_type_id", "location_type", "location_id"),
        Index("ix_adverse_event_recorder_type_id", "recorder_type", "recorder_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    adverse_event_id = Column(
        BigInteger,
        adverse_event_id_seq,
        server_default=adverse_event_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    actuality = Column(
        Enum(
            AdverseEventActuality,
            name="adverse_event_actuality",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    date_start = Column(DateTime(timezone=True), nullable=True)
    date_end = Column(DateTime(timezone=True), nullable=True)

    # subject (1..1)
    subject_reference = Column(String, nullable=True)
    subject_type = Column(String, nullable=True)
    subject_id = Column(BigInteger, nullable=True)
    subject_identifier_system = Column(String, nullable=True)
    subject_identifier_value = Column(String, nullable=True)

    # location (0..1)
    location_reference = Column(String, nullable=True)
    location_type = Column(String, nullable=True)
    location_id = Column(BigInteger, nullable=True)
    location_identifier_system = Column(String, nullable=True)
    location_identifier_value = Column(String, nullable=True)

    # recorder (0..1)
    recorder_reference = Column(String, nullable=True)
    recorder_type = Column(String, nullable=True)
    recorder_id = Column(BigInteger, nullable=True)
    recorder_identifier_system = Column(String, nullable=True)
    recorder_identifier_value = Column(String, nullable=True)

    tokens = relationship(
        "AdverseEventToken",
        back_populates="adverse_event",
        cascade="all, delete-orphan",
    )
    references = relationship(
        "AdverseEventReference",
        back_populates="adverse_event",
        cascade="all, delete-orphan",
    )
