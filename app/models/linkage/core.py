from sqlalchemy import BigInteger, Column, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin
from app.models.shared.resource_types import ANY_RESOURCE_TYPES

linkage_id_seq = Sequence(
    "linkage_pub_seq", start=950000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters. `item.resource` is Reference(Any) (the shared
# tuple: `is_any()` checks identity).
AUTHOR_TYPES = ("Practitioner", "PractitionerRole", "Organization")
ITEM_TYPES = ANY_RESOURCE_TYPES


class LinkageModel(TenantAuditMixin, Base):
    """FHIR R4 Linkage - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.linkage). Every other column and child table
    exists only because a FHIR R4 Linkage search parameter filters on it
    (https://www.hl7.org/fhir/R4/linkage.html#search) and is derived from `content` on every
    write by app.repository.linkage._indexer.

    Search parameter -> storage:
      author         -> author_reference/_type/_id + author_identifier_* (0..1)
      item, source   -> LinkageItem (one row per item: its `type` and its `resource`,
                        Reference(Any); `source` reads the rows whose type is `source`)
      _id            -> linkage_id;  _lastUpdated -> updated_at/created_at

    `active` has no search parameter (R4 defines none) and lives only in `content`, like
    `extension`.

    No `user_id`: a Linkage is a shared tenant-level entity. No DB-level CHECK or UNIQUE
    constraints."""

    __tablename__ = "linkage"
    __table_args__ = (Index("ix_linkage_author_type_id", "author_type", "author_id"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    linkage_id = Column(
        BigInteger,
        linkage_id_seq,
        server_default=linkage_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    # author (0..1; Practitioner | PractitionerRole | Organization)
    author_reference = Column(String, nullable=True)
    author_type = Column(String, nullable=True)
    author_id = Column(BigInteger, nullable=True)
    author_identifier_system = Column(String, nullable=True)
    author_identifier_value = Column(String, nullable=True)

    items = relationship(
        "LinkageItem",
        back_populates="linkage",
        cascade="all, delete-orphan",
    )
