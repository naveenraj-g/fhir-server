from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import ImagingStudyStatus

imaging_study_id_seq = Sequence(
    "imaging_study_pub_seq", start=750000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters held on the row.
SUBJECT_TYPES = ("Group", "Device", "Patient")
ENCOUNTER_TYPES = ("Encounter",)
REFERRER_TYPES = ("Practitioner", "PractitionerRole")
# ... and of the repeating ones, held in ImagingStudyReference rows.
REFERENCE_TYPES = {
    "basedon": (
        "Appointment",
        "AppointmentResponse",
        "CarePlan",
        "Task",
        "ServiceRequest",
    ),
    "endpoint": ("Endpoint",),
    "interpreter": ("Practitioner", "PractitionerRole"),
    "performer": (
        "Practitioner",
        "Organization",
        "CareTeam",
        "Device",
        "Patient",
        "PractitionerRole",
        "RelatedPerson",
    ),
}
# search parameter -> element(s) it reads
REFERENCE_PARAMS = {
    "basedon": "basedOn",
    "endpoint": "endpoint | ImagingStudy.series.endpoint",
    "interpreter": "interpreter",
    "performer": "series.performer.actor",
}


class ImagingStudyModel(TenantAuditMixin, Base):
    """FHIR R4 ImagingStudy - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.imaging_study). Every other column and child
    table exists only because a FHIR R4 ImagingStudy search parameter filters on it
    (https://www.hl7.org/fhir/R4/imagingstudy.html#search) and is derived from `content` on
    every write by app.repository.imaging_study._indexer.

    Search parameter -> storage:
      status           -> status (enum `imaging_study_status`)
      started          -> started_start/_end (the half-open range the dateTime covers)
      subject, patient -> subject_reference/_type/_id + subject_identifier_*
                          (`patient` is `subject` narrowed to Patients)
      encounter        -> encounter_*;  referrer -> referrer_*
      identifier       -> ImagingStudyIdentifier
      modality (`series.modality`), bodysite (`series.bodySite`), dicom-class
      (`series.instance.sopClass`), reason (`reasonCode`), series (`series.uid`),
      instance (`series.instance.uid`)
                       -> ImagingStudyToken (one shared table, told apart by `param`)
      basedon, endpoint (`endpoint` and `series.endpoint`), interpreter,
      performer (`series.performer.actor`)
                       -> ImagingStudyReference (told apart by `param`)
      _id              -> imaging_study_id;  _lastUpdated -> updated_at/created_at

    Everything without a parameter (the top-level `modality`, the counts,
    `procedureReference` / `procedureCode`, `location`, `reasonReference`, `note`,
    `description`, `series.laterality` / `.specimen` / `.started`, ...) lives only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "imaging_study"
    __table_args__ = (
        Index("ix_imaging_study_started", "started_start", "started_end"),
        Index("ix_imaging_study_subject_type_id", "subject_type", "subject_id"),
        Index("ix_imaging_study_encounter_type_id", "encounter_type", "encounter_id"),
        Index("ix_imaging_study_referrer_type_id", "referrer_type", "referrer_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    imaging_study_id = Column(
        BigInteger,
        imaging_study_id_seq,
        server_default=imaging_study_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            ImagingStudyStatus,
            name="imaging_study_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    started_start = Column(DateTime(timezone=True), nullable=True)
    started_end = Column(DateTime(timezone=True), nullable=True)

    # subject (1..1)
    subject_reference = Column(String, nullable=True)
    subject_type = Column(String, nullable=True)
    subject_id = Column(BigInteger, nullable=True)
    subject_identifier_system = Column(String, nullable=True)
    subject_identifier_value = Column(String, nullable=True)

    # encounter (0..1)
    encounter_reference = Column(String, nullable=True)
    encounter_type = Column(String, nullable=True)
    encounter_id = Column(BigInteger, nullable=True)
    encounter_identifier_system = Column(String, nullable=True)
    encounter_identifier_value = Column(String, nullable=True)

    # referrer (0..1)
    referrer_reference = Column(String, nullable=True)
    referrer_type = Column(String, nullable=True)
    referrer_id = Column(BigInteger, nullable=True)
    referrer_identifier_system = Column(String, nullable=True)
    referrer_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "ImagingStudyIdentifier",
        back_populates="imaging_study",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "ImagingStudyToken",
        back_populates="imaging_study",
        cascade="all, delete-orphan",
    )
    references = relationship(
        "ImagingStudyReference",
        back_populates="imaging_study",
        cascade="all, delete-orphan",
    )
