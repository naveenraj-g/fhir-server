from sqlalchemy import BigInteger, Column, DateTime, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin
from app.models.shared.resource_types import ANY_RESOURCE_TYPES

basic_id_seq = Sequence(
    "basic_pub_seq", start=960000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters. `subject` is Reference(Any) (the shared tuple:
# `is_any()` checks identity).
SUBJECT_TYPES = ANY_RESOURCE_TYPES
AUTHOR_TYPES = (
    "Practitioner",
    "Organization",
    "Patient",
    "PractitionerRole",
    "RelatedPerson",
)


class BasicModel(TenantAuditMixin, Base):
    """FHIR R4 Basic - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.basic). Every other column and child table
    exists only because a FHIR R4 Basic search parameter filters on it
    (https://www.hl7.org/fhir/R4/basic.html#search) and is derived from `content` on every write
    by app.repository.basic._indexer.

    Search parameter -> storage:
      author           -> author_reference/_type/_id + author_identifier_* (0..1)
      subject, patient -> subject_reference/_type/_id + subject_identifier_* (0..1
                          Reference(Any); `patient` is `subject` narrowed to Patients)
      created          -> created_start/_end (the half-open range the `date` covers)
      identifier       -> BasicIdentifier
      code             -> BasicCode (one row per coding of the single CodeableConcept)
      _id              -> basic_id;  _lastUpdated -> updated_at/created_at

    Nothing else is indexed: `extension` and the rest live only in `content`.

    No `user_id`: a Basic is a shared tenant-level entity. No DB-level CHECK or UNIQUE
    constraints."""

    __tablename__ = "basic"
    __table_args__ = (
        Index("ix_basic_created", "created_start", "created_end"),
        Index("ix_basic_subject_type_id", "subject_type", "subject_id"),
        Index("ix_basic_author_type_id", "author_type", "author_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    basic_id = Column(
        BigInteger,
        basic_id_seq,
        server_default=basic_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    created_start = Column(DateTime(timezone=True), nullable=True)
    created_end = Column(DateTime(timezone=True), nullable=True)

    # subject (0..1 Reference(Any))
    subject_reference = Column(String, nullable=True)
    subject_type = Column(String, nullable=True)
    subject_id = Column(BigInteger, nullable=True)
    subject_identifier_system = Column(String, nullable=True)
    subject_identifier_value = Column(String, nullable=True)

    # author (0..1; Practitioner | Organization | Patient | PractitionerRole | RelatedPerson)
    author_reference = Column(String, nullable=True)
    author_type = Column(String, nullable=True)
    author_id = Column(BigInteger, nullable=True)
    author_identifier_system = Column(String, nullable=True)
    author_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "BasicIdentifier", back_populates="basic", cascade="all, delete-orphan"
    )
    codes = relationship(
        "BasicCode", back_populates="basic", cascade="all, delete-orphan"
    )
