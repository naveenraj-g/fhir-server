from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin
from app.models.shared.resource_types import ANY_RESOURCE_TYPES

from .enums import DocumentManifestStatus

document_manifest_id_seq = Sequence(
    "document_manifest_pub_seq", start=930000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters. `content` (searched as `item`) and
# `related.ref` are Reference(Any) (the shared tuple: `is_any()` checks identity).
SUBJECT_TYPES = ("Practitioner", "Group", "Device", "Patient")
AUTHOR_TYPES = (
    "Practitioner",
    "PractitionerRole",
    "Organization",
    "Device",
    "Patient",
    "RelatedPerson",
)
RECIPIENT_TYPES = (
    "Patient",
    "Practitioner",
    "PractitionerRole",
    "RelatedPerson",
    "Organization",
)
ITEM_TYPES = ANY_RESOURCE_TYPES
RELATED_REF_TYPES = ANY_RESOURCE_TYPES


class DocumentManifestModel(TenantAuditMixin, Base):
    """FHIR R4 DocumentManifest - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.document_manifest). Every other column and
    child table exists only because a FHIR R4 DocumentManifest search parameter filters on it
    (https://www.hl7.org/fhir/R4/documentmanifest.html#search) and is derived from `content` on
    every write by app.repository.document_manifest._indexer.

    Search parameter -> storage:
      status           -> status (enum `document_manifest_status`)
      created          -> created_start/_end (the half-open range the dateTime covers)
      description      -> description / description_norm
      source           -> source (a uri)
      subject, patient -> subject_reference/_type/_id + subject_identifier_* (0..1;
                          `patient` is `subject` narrowed to Patients)
      identifier,
      related-id       -> DocumentManifestIdentifier (one shared table: `identifier` reads
                          masterIdentifier and every identifier, `related-id` reads
                          related.identifier)
      type             -> DocumentManifestToken
      author, recipient,
      item, related-ref -> DocumentManifestReference (one shared table: `item` reads `content`,
                          `related-ref` reads related.ref; both Reference(Any))
      _id              -> document_manifest_id;  _lastUpdated -> updated_at/created_at

    `masterIdentifier` is searched as an `identifier`; the 0..* `related` backbone has no other
    searchable element. Everything else lives only in `content`.

    No `user_id`: a DocumentManifest is a shared tenant-level entity. No DB-level CHECK or
    UNIQUE constraints."""

    __tablename__ = "document_manifest"
    __table_args__ = (
        Index("ix_document_manifest_created", "created_start", "created_end"),
        Index("ix_document_manifest_subject_type_id", "subject_type", "subject_id"),
        Index(
            "ix_document_manifest_description_norm",
            "description_norm",
            postgresql_ops={"description_norm": "text_pattern_ops"},
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    document_manifest_id = Column(
        BigInteger,
        document_manifest_id_seq,
        server_default=document_manifest_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            DocumentManifestStatus,
            name="document_manifest_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    created_start = Column(DateTime(timezone=True), nullable=True)
    created_end = Column(DateTime(timezone=True), nullable=True)
    description = Column(String, nullable=True)
    description_norm = Column(String, nullable=True)
    source = Column(String, nullable=True, index=True)

    # subject (0..1; Practitioner | Group | Device | Patient)
    subject_reference = Column(String, nullable=True)
    subject_type = Column(String, nullable=True)
    subject_id = Column(BigInteger, nullable=True)
    subject_identifier_system = Column(String, nullable=True)
    subject_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "DocumentManifestIdentifier",
        back_populates="document_manifest",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "DocumentManifestToken",
        back_populates="document_manifest",
        cascade="all, delete-orphan",
    )
    references = relationship(
        "DocumentManifestReference",
        back_populates="document_manifest",
        cascade="all, delete-orphan",
    )
