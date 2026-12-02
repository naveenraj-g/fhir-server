from sqlalchemy import BigInteger, Column, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import MessageHeaderResponseCode

message_header_id_seq = Sequence(
    "message_header_pub_seq", start=920000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference parameters.
SENDER_TYPES = (
    "Practitioner",
    "Organization",
    "PractitionerRole",
)  # also `responsible`
AUTHOR_TYPES = ("Practitioner", "PractitionerRole")  # also `enterer`
RECEIVER_TYPES = ("Practitioner", "Organization", "PractitionerRole")
TARGET_TYPES = ("Device",)


class MessageHeaderModel(TenantAuditMixin, Base):
    """FHIR R4 MessageHeader - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.message_header). Every other column and child
    table exists only because a FHIR R4 MessageHeader search parameter filters on it
    (https://www.hl7.org/fhir/R4/messageheader.html#search) and is derived from `content` on
    every write by app.repository.message_header._indexer.

    Search parameter -> storage:
      event             -> event_system / event_code (`event[x]`: a Coding keeps its system, a
                           uri is held as the code with no system)
      code              -> response_code (enum `message_header_response_code`)
      response-id       -> response_identifier (`response.identifier`, an id: the code only)
      source            -> source_name / source_name_norm
      source-uri        -> source_endpoint (a uri)
      sender, enterer, author, responsible
                        -> {prefix}_reference/_type/_id + {prefix}_identifier_*
      destination, destination-uri, receiver, target
                        -> MessageHeaderDestination (one row per destination)
      focus             -> MessageHeaderFocus (one row per Reference(Any))
      _id -> message_header_id;  _lastUpdated -> updated_at/created_at

    `source.software` / `.version` / `.contact`, `reason`, `response.details`, `definition` and
    `extension` have no search parameter and live only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "message_header"
    __table_args__ = (
        Index("ix_message_header_event", "event_system", "event_code"),
        Index("ix_message_header_source_name_norm", "source_name_norm"),
        Index("ix_message_header_sender_type_id", "sender_type", "sender_id"),
        Index("ix_message_header_enterer_type_id", "enterer_type", "enterer_id"),
        Index("ix_message_header_author_type_id", "author_type", "author_id"),
        Index(
            "ix_message_header_responsible_type_id",
            "responsible_type",
            "responsible_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    message_header_id = Column(
        BigInteger,
        message_header_id_seq,
        server_default=message_header_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    event_system = Column(String, nullable=True)
    event_code = Column(String, nullable=True)
    response_code = Column(
        Enum(
            MessageHeaderResponseCode,
            name="message_header_response_code",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    response_identifier = Column(String, nullable=True, index=True)
    source_name = Column(String, nullable=True)
    source_name_norm = Column(String, nullable=True)
    source_endpoint = Column(String, nullable=True, index=True)

    # sender (0..1)
    sender_reference = Column(String, nullable=True)
    sender_type = Column(String, nullable=True)
    sender_id = Column(BigInteger, nullable=True)
    sender_identifier_system = Column(String, nullable=True)
    sender_identifier_value = Column(String, nullable=True)

    # enterer (0..1)
    enterer_reference = Column(String, nullable=True)
    enterer_type = Column(String, nullable=True)
    enterer_id = Column(BigInteger, nullable=True)
    enterer_identifier_system = Column(String, nullable=True)
    enterer_identifier_value = Column(String, nullable=True)

    # author (0..1)
    author_reference = Column(String, nullable=True)
    author_type = Column(String, nullable=True)
    author_id = Column(BigInteger, nullable=True)
    author_identifier_system = Column(String, nullable=True)
    author_identifier_value = Column(String, nullable=True)

    # responsible (0..1)
    responsible_reference = Column(String, nullable=True)
    responsible_type = Column(String, nullable=True)
    responsible_id = Column(BigInteger, nullable=True)
    responsible_identifier_system = Column(String, nullable=True)
    responsible_identifier_value = Column(String, nullable=True)

    destinations = relationship(
        "MessageHeaderDestination",
        back_populates="message_header",
        cascade="all, delete-orphan",
    )
    focuses = relationship(
        "MessageHeaderFocus",
        back_populates="message_header",
        cascade="all, delete-orphan",
    )
