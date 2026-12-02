from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    Enum,
    Index,
    Sequence,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import ResearchStudyStatus

research_study_id_seq = Sequence(
    "research_study_pub_seq", start=890000, increment=1, metadata=Base.metadata
)

# R4 targets of the two reference columns.
SPONSOR_TYPES = ("Organization",)
PRINCIPAL_INVESTIGATOR_TYPES = ("Practitioner", "PractitionerRole")


class ResearchStudyModel(TenantAuditMixin, Base):
    """FHIR R4 ResearchStudy - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.research_study). Every other column and child
    table exists only because a FHIR R4 ResearchStudy search parameter filters on it
    (https://www.hl7.org/fhir/R4/researchstudy.html#search) and is derived from `content` on
    every write by app.repository.research_study._indexer.

    Search parameter -> storage:
      status               -> status (enum `research_study_status`)
      title                -> title / title_norm (as written and normalized)
      date                 -> period_start/_end (the half-open range `period` covers)
      sponsor              -> sponsor_reference/_type/_id + sponsor_identifier_*
      principalinvestigator
                           -> principal_investigator_*
      identifier           -> ResearchStudyIdentifier
      category, focus, keyword, location
                           -> ResearchStudyToken (`param` says which)
      partof, protocol, site
                           -> ResearchStudyReference (`param` says which)
      _id -> research_study_id;  _lastUpdated -> updated_at/created_at

    Everything without a parameter (`primaryPurposeType`, `phase`, `condition`, `contact`,
    `relatedArtifact`, `description`, `enrollment`, `reasonStopped`, `note`, `arm`, `objective`)
    lives only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "research_study"
    __table_args__ = (
        Index("ix_research_study_period", "period_start", "period_end"),
        Index("ix_research_study_title_norm", "title_norm"),
        Index("ix_research_study_sponsor_type_id", "sponsor_type", "sponsor_id"),
        Index(
            "ix_research_study_principal_investigator_type_id",
            "principal_investigator_type",
            "principal_investigator_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    research_study_id = Column(
        BigInteger,
        research_study_id_seq,
        server_default=research_study_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            ResearchStudyStatus,
            name="research_study_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    title = Column(String, nullable=True)
    title_norm = Column(String, nullable=True)
    period_start = Column(DateTime(timezone=True), nullable=True)
    period_end = Column(DateTime(timezone=True), nullable=True)

    # sponsor (0..1)
    sponsor_reference = Column(String, nullable=True)
    sponsor_type = Column(String, nullable=True)
    sponsor_id = Column(BigInteger, nullable=True)
    sponsor_identifier_system = Column(String, nullable=True)
    sponsor_identifier_value = Column(String, nullable=True)

    # principal_investigator (0..1)
    principal_investigator_reference = Column(String, nullable=True)
    principal_investigator_type = Column(String, nullable=True)
    principal_investigator_id = Column(BigInteger, nullable=True)
    principal_investigator_identifier_system = Column(String, nullable=True)
    principal_investigator_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "ResearchStudyIdentifier",
        back_populates="research_study",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "ResearchStudyToken",
        back_populates="research_study",
        cascade="all, delete-orphan",
    )
    references = relationship(
        "ResearchStudyReference",
        back_populates="research_study",
        cascade="all, delete-orphan",
    )
