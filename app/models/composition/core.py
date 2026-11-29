from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin
from app.models.shared.resource_types import ANY_RESOURCE_TYPES

from .enums import CompositionConfidentiality, CompositionStatus

composition_id_seq = Sequence(
    "composition_pub_seq", start=650000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters. `subject` and `section.entry` are
# Reference(Any) (the shared tuple: `is_any()` checks identity).
SUBJECT_TYPES = ANY_RESOURCE_TYPES
ENTRY_TYPES = ANY_RESOURCE_TYPES
ENCOUNTER_TYPES = ("Encounter", "EpisodeOfCare")
AUTHOR_TYPES = (
    "Practitioner",
    "Organization",
    "Device",
    "Patient",
    "PractitionerRole",
    "RelatedPerson",
)
ATTESTER_TYPES = (
    "Practitioner",
    "Organization",
    "Patient",
    "PractitionerRole",
    "RelatedPerson",
)
RELATED_TYPES = ("Composition",)


class CompositionModel(TenantAuditMixin, Base):
    """FHIR R4 Composition - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.composition). Every other column and child
    table exists only because a FHIR R4 Composition search parameter filters on it
    (https://www.hl7.org/fhir/R4/composition.html#search) and is derived from `content` on every
    write by app.repository.composition._indexer.

    Search parameter -> storage:
      status           -> status (enum `composition_status`)
      confidentiality  -> confidentiality (enum `composition_confidentiality`)
      date             -> date_start/_end (the half-open range the dateTime covers)
      title            -> title / title_norm
      subject, patient -> subject_reference/_type/_id + subject_identifier_* (0..1
                          Reference(Any); `patient` is `subject` narrowed to Patients)
      encounter        -> encounter_reference/_type/_id + encounter_identifier_*
      identifier       -> CompositionIdentifier (the single 0..1 identifier)
      type, category,
      context, section -> CompositionToken (one shared table: `context` reads event.code,
                          `section` reads section.code)
      attester, author,
      entry            -> CompositionReference (one shared table: attester.party, author,
                          section.entry)
      period           -> CompositionEvent (event.period)
      related-id,
      related-ref      -> CompositionRelatesTo (relatesTo.targetIdentifier / targetReference)
      _id              -> composition_id;  _lastUpdated -> updated_at/created_at

    **R4's expressions read the top-level `section` only** (`Composition.section.code` /
    `.entry`): a nested `section.section` is stored and its references are existence-checked, but
    it is not indexed. `custodian` and everything else without a search parameter live only in
    `content`.

    No `user_id`: a Composition is a shared tenant-level entity. No DB-level CHECK or UNIQUE
    constraints."""

    __tablename__ = "composition"
    __table_args__ = (
        Index("ix_composition_date", "date_start", "date_end"),
        Index("ix_composition_subject_type_id", "subject_type", "subject_id"),
        Index(
            "ix_composition_title_norm",
            "title_norm",
            postgresql_ops={"title_norm": "text_pattern_ops"},
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    composition_id = Column(
        BigInteger,
        composition_id_seq,
        server_default=composition_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            CompositionStatus,
            name="composition_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    confidentiality = Column(
        Enum(
            CompositionConfidentiality,
            name="composition_confidentiality",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
    )
    date_start = Column(DateTime(timezone=True), nullable=True)
    date_end = Column(DateTime(timezone=True), nullable=True)
    title = Column(String, nullable=True)
    title_norm = Column(String, nullable=True)

    # subject (0..1 Reference(Any))
    subject_reference = Column(String, nullable=True)
    subject_type = Column(String, nullable=True)
    subject_id = Column(BigInteger, nullable=True)
    subject_identifier_system = Column(String, nullable=True)
    subject_identifier_value = Column(String, nullable=True)

    # encounter (0..1; Encounter | EpisodeOfCare)
    encounter_reference = Column(String, nullable=True)
    encounter_type = Column(String, nullable=True)
    encounter_id = Column(BigInteger, nullable=True, index=True)
    encounter_identifier_system = Column(String, nullable=True)
    encounter_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "CompositionIdentifier",
        back_populates="composition",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "CompositionToken", back_populates="composition", cascade="all, delete-orphan"
    )
    references = relationship(
        "CompositionReference",
        back_populates="composition",
        cascade="all, delete-orphan",
    )
    events = relationship(
        "CompositionEvent", back_populates="composition", cascade="all, delete-orphan"
    )
    relations = relationship(
        "CompositionRelatesTo",
        back_populates="composition",
        cascade="all, delete-orphan",
    )
