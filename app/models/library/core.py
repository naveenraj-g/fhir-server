from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import LibraryStatus

library_id_seq = Sequence(
    "library_pub_seq", start=880000, increment=1, metadata=Base.metadata
)


class LibraryModel(TenantAuditMixin, Base):
    """FHIR R4 Library - stored whole in `content`, with the canonical-resource search index
    ActivityDefinition, PlanDefinition and Measure use.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.library). Every other column and child table
    exists only because a FHIR R4 Library search parameter filters on it
    (https://www.hl7.org/fhir/R4/library.html#search), and is derived from `content` on every
    write by app.repository.library._indexer.

    Search parameter -> storage:
      url                   -> url (uri; exact, `:below` / `:above`)
      version               -> version (a string read as a token: the code only, exact)
      name, title,
      description,
      publisher             -> name/name_norm, title/title_norm, description/description_norm,
                               publisher/publisher_norm (as written and normalized)
      status                -> status (enum `library_status`)
      date                  -> date_start/_end (the half-open range the dateTime covers)
      effective             -> effective_start/_end (effectivePeriod; NULL = open)
      identifier            -> LibraryIdentifier
      jurisdiction, topic,
      type, content-type,
      context-type, context -> LibraryToken (told apart by `param`;
                               `context-type` / `context` carry the useContext's slot)
      context-quantity      -> LibraryContextQuantity (a Quantity or a Range)
      context-type-value,
      context-type-quantity -> composites over the useContext rows (same slot)
      composed-of, depends-on, derived-from, predecessor, successor
                            -> LibraryReference (one row per relatedArtifact canonical URL)
      _id                   -> library_id;  _lastUpdated -> updated_at/created_at

    `subject[x]`, `subtitle`, `experimental`, `purpose`, `usage`, `copyright`, `approvalDate`,
    `lastReviewDate`, `author`, `editor`, `reviewer`, `endorser`, `parameter`, `dataRequirement`
    and the attachments' data live only in `content`: the base64 `content.data` is stored in
    Postgres as sent (the server has no file storage).

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "library"
    __table_args__ = (
        Index("ix_library_date", "date_start", "date_end"),
        Index("ix_library_effective", "effective_start", "effective_end"),
        Index("ix_library_name_norm", "name_norm"),
        Index("ix_library_title_norm", "title_norm"),
        Index("ix_library_url", "url"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    library_id = Column(
        BigInteger,
        library_id_seq,
        server_default=library_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            LibraryStatus,
            name="library_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    url = Column(String, nullable=True)
    version = Column(String, nullable=True)
    name = Column(String, nullable=True)
    name_norm = Column(String, nullable=True)
    title = Column(String, nullable=True)
    title_norm = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    description_norm = Column(Text, nullable=True)
    publisher = Column(String, nullable=True)
    publisher_norm = Column(String, nullable=True)

    # date (0..1 dateTime) and effectivePeriod: half-open [start, end) ranges.
    date_start = Column(DateTime(timezone=True), nullable=True)
    date_end = Column(DateTime(timezone=True), nullable=True)
    effective_start = Column(DateTime(timezone=True), nullable=True)
    effective_end = Column(DateTime(timezone=True), nullable=True)

    identifiers = relationship(
        "LibraryIdentifier",
        back_populates="definition",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "LibraryToken",
        back_populates="definition",
        cascade="all, delete-orphan",
    )
    context_quantities = relationship(
        "LibraryContextQuantity",
        back_populates="definition",
        cascade="all, delete-orphan",
    )
    references = relationship(
        "LibraryReference",
        back_populates="definition",
        cascade="all, delete-orphan",
    )
