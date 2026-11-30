from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import MediaStatus

media_id_seq = Sequence(
    "media_pub_seq", start=760000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters held on the row.
SUBJECT_TYPES = (
    "Practitioner",
    "Group",
    "Specimen",
    "Device",
    "Patient",
    "PractitionerRole",
    "Location",
)
ENCOUNTER_TYPES = ("Encounter",)
OPERATOR_TYPES = (
    "Practitioner",
    "Organization",
    "CareTeam",
    "Device",
    "Patient",
    "PractitionerRole",
    "RelatedPerson",
)
DEVICE_TYPES = ("Device", "DeviceMetric")
# ... and of the repeating one, held in MediaReference rows.
REFERENCE_TYPES = {"based-on": ("CarePlan", "ServiceRequest")}
# search parameter -> element it reads
REFERENCE_PARAMS = {"based-on": "basedOn"}


class MediaModel(TenantAuditMixin, Base):
    """FHIR R4 Media - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.media). Every other column and child table
    exists only because a FHIR R4 Media search parameter filters on it
    (https://www.hl7.org/fhir/R4/media.html#search) and is derived from `content` on every write
    by app.repository.media._indexer.

    Search parameter -> storage:
      status           -> status (enum `media_status`)
      created          -> created_start/_end (the half-open range `created[x]` covers; not the
                          row's own `created_at`)
      subject, patient -> subject_reference/_type/_id + subject_identifier_*
                          (`patient` is `subject` narrowed to Patients)
      encounter        -> encounter_*;  operator -> operator_*;  device -> device_*
      identifier       -> MediaIdentifier
      type, modality, view, site (`bodySite`)
                       -> MediaToken (one shared table, told apart by `param`)
      based-on         -> MediaReference
      _id              -> media_id;  _lastUpdated -> updated_at/created_at

    Everything without a parameter (`partOf`, `issued`, `reasonCode`, `deviceName`, `height`,
    `width`, `frames`, `duration`, `content`, `note`) lives only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "media"
    __table_args__ = (
        Index("ix_media_created", "created_start", "created_end"),
        Index("ix_media_subject_type_id", "subject_type", "subject_id"),
        Index("ix_media_encounter_type_id", "encounter_type", "encounter_id"),
        Index("ix_media_operator_type_id", "operator_type", "operator_id"),
        Index("ix_media_device_type_id", "device_type", "device_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    media_id = Column(
        BigInteger,
        media_id_seq,
        server_default=media_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped). Not to be confused
    # with the element `Media.content`, which is one key inside it.
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            MediaStatus,
            name="media_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    created_start = Column(DateTime(timezone=True), nullable=True)
    created_end = Column(DateTime(timezone=True), nullable=True)

    # subject (0..1)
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

    # operator (0..1)
    operator_reference = Column(String, nullable=True)
    operator_type = Column(String, nullable=True)
    operator_id = Column(BigInteger, nullable=True)
    operator_identifier_system = Column(String, nullable=True)
    operator_identifier_value = Column(String, nullable=True)

    # device (0..1)
    device_reference = Column(String, nullable=True)
    device_type = Column(String, nullable=True)
    device_id = Column(BigInteger, nullable=True)
    device_identifier_system = Column(String, nullable=True)
    device_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "MediaIdentifier", back_populates="media", cascade="all, delete-orphan"
    )
    tokens = relationship(
        "MediaToken", back_populates="media", cascade="all, delete-orphan"
    )
    references = relationship(
        "MediaReference", back_populates="media", cascade="all, delete-orphan"
    )
