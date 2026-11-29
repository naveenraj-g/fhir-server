from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin
from app.models.shared.resource_types import ANY_RESOURCE_TYPES

from .enums import ListStatus

list_resource_id_seq = Sequence(
    "list_resource_pub_seq", start=660000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters. `entry.item` is Reference(Any) (the shared
# tuple: `is_any()` checks identity).
SUBJECT_TYPES = ("Patient", "Group", "Device", "Location")
ENCOUNTER_TYPES = ("Encounter",)
SOURCE_TYPES = ("Practitioner", "PractitionerRole", "Patient", "Device")
ITEM_TYPES = ANY_RESOURCE_TYPES


class ListModel(TenantAuditMixin, Base):
    """FHIR R4 List - content-based storage, like every other resource. The Python modules are
    named `list_resource` because a module called `list` would shadow the built-in.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.list_resource). Every other column and child
    table exists only because a FHIR R4 List search parameter filters on it
    (https://www.hl7.org/fhir/R4/list.html#search) and is derived from `content` on every write
    by app.repository.list_resource._indexer.

    Search parameter -> storage:
      status             -> status (enum `list_status`)
      date               -> date_start/_end (the half-open range the dateTime covers)
      title              -> title / title_norm
      subject, patient   -> subject_reference/_type/_id + subject_identifier_* (0..1;
                            `patient` is `subject` narrowed to Patients)
      encounter          -> encounter_reference/_type/_id + encounter_identifier_*
      source             -> source_reference/_type/_id + source_identifier_*
      identifier         -> ListIdentifier
      code, empty-reason -> ListToken (one shared table, told apart by `param`)
      item               -> ListItem (entry.item)
      notes              -> ListNote (note.text)
      _id                -> list_resource_id;  _lastUpdated -> updated_at/created_at

    `mode`, `orderedBy` and every `entry` element but `item` (`flag`, `deleted`, `date`) have no
    search parameter and live only in `content`.

    No `user_id`: a List is a shared tenant-level entity. No DB-level CHECK or UNIQUE
    constraints."""

    __tablename__ = "list_resource"
    __table_args__ = (
        Index("ix_list_resource_date", "date_start", "date_end"),
        Index("ix_list_resource_subject_type_id", "subject_type", "subject_id"),
        Index("ix_list_resource_source_type_id", "source_type", "source_id"),
        Index(
            "ix_list_resource_title_norm",
            "title_norm",
            postgresql_ops={"title_norm": "text_pattern_ops"},
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    list_resource_id = Column(
        BigInteger,
        list_resource_id_seq,
        server_default=list_resource_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            ListStatus,
            name="list_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    date_start = Column(DateTime(timezone=True), nullable=True)
    date_end = Column(DateTime(timezone=True), nullable=True)
    title = Column(String, nullable=True)
    title_norm = Column(String, nullable=True)

    # subject (0..1)
    subject_reference = Column(String, nullable=True)
    subject_type = Column(String, nullable=True)
    subject_id = Column(BigInteger, nullable=True)
    subject_identifier_system = Column(String, nullable=True)
    subject_identifier_value = Column(String, nullable=True)

    # encounter (0..1)
    encounter_reference = Column(String, nullable=True)
    encounter_type = Column(String, nullable=True)
    encounter_id = Column(BigInteger, nullable=True, index=True)
    encounter_identifier_system = Column(String, nullable=True)
    encounter_identifier_value = Column(String, nullable=True)

    # source (0..1)
    source_reference = Column(String, nullable=True)
    source_type = Column(String, nullable=True)
    source_id = Column(BigInteger, nullable=True)
    source_identifier_system = Column(String, nullable=True)
    source_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "ListIdentifier", back_populates="list_row", cascade="all, delete-orphan"
    )
    tokens = relationship(
        "ListToken", back_populates="list_row", cascade="all, delete-orphan"
    )
    items = relationship(
        "ListItem", back_populates="list_row", cascade="all, delete-orphan"
    )
    notes = relationship(
        "ListNote", back_populates="list_row", cascade="all, delete-orphan"
    )
