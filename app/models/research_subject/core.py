from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import ResearchSubjectStatus

research_subject_id_seq = Sequence(
    "research_subject_pub_seq", start=900000, increment=1, metadata=Base.metadata
)

# R4 targets of the two reference columns.
STUDY_TYPES = ("ResearchStudy",)
INDIVIDUAL_TYPES = ("Patient",)


class ResearchSubjectModel(TenantAuditMixin, Base):
    """FHIR R4 ResearchSubject - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.research_subject). Every other column and
    child table exists only because a FHIR R4 ResearchSubject search parameter filters on it
    (https://www.hl7.org/fhir/R4/researchsubject.html#search) and is derived from `content` on
    every write by app.repository.research_subject._indexer.

    Search parameter -> storage:
      status            -> status (enum `research_subject_status`)
      date              -> period_start/_end (the half-open range `period` covers)
      study             -> study_reference/_type/_id + study_identifier_*
      individual, patient
                        -> individual_* (the same element, Reference(Patient))
      identifier        -> ResearchSubjectIdentifier
      _id -> research_subject_id;  _lastUpdated -> updated_at/created_at

    `assignedArm`, `actualArm`, `consent` and `extension` have no search parameter and live only
    in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "research_subject"
    __table_args__ = (
        Index("ix_research_subject_period", "period_start", "period_end"),
        Index("ix_research_subject_study_type_id", "study_type", "study_id"),
        Index(
            "ix_research_subject_individual_type_id", "individual_type", "individual_id"
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    research_subject_id = Column(
        BigInteger,
        research_subject_id_seq,
        server_default=research_subject_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            ResearchSubjectStatus,
            name="research_subject_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    period_start = Column(DateTime(timezone=True), nullable=True)
    period_end = Column(DateTime(timezone=True), nullable=True)

    # study (1..1)
    study_reference = Column(String, nullable=True)
    study_type = Column(String, nullable=True)
    study_id = Column(BigInteger, nullable=True)
    study_identifier_system = Column(String, nullable=True)
    study_identifier_value = Column(String, nullable=True)

    # individual (1..1)
    individual_reference = Column(String, nullable=True)
    individual_type = Column(String, nullable=True)
    individual_id = Column(BigInteger, nullable=True)
    individual_identifier_system = Column(String, nullable=True)
    individual_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "ResearchSubjectIdentifier",
        back_populates="research_subject",
        cascade="all, delete-orphan",
    )
