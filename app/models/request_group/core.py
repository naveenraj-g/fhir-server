from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import RequestGroupIntent, RequestGroupPriority, RequestGroupStatus

request_group_id_seq = Sequence(
    "request_group_pub_seq", start=800000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters held on the row ...
SUBJECT_TYPES = ("Group", "Patient")
ENCOUNTER_TYPES = ("Encounter",)
AUTHOR_TYPES = ("Practitioner", "Device", "PractitionerRole")
# ... and of the repeating ones, held in RequestGroupReference rows.
REFERENCE_TYPES = {
    "participant": (
        "Practitioner",
        "Device",
        "Patient",
        "PractitionerRole",
        "RelatedPerson",
    ),
    # R4 names no target type for this canonical (neither the element nor the search
    # parameter does): the search matches the stored string, and these are the definition
    # resources R4 lets the other `instantiates-canonical` parameters name.
    "instantiates-canonical": (
        "PlanDefinition",
        "ActivityDefinition",
        "Questionnaire",
        "Measure",
        "OperationDefinition",
    ),
}
# search parameter -> element it reads (`instantiates-canonical` is declared on its own)
REFERENCE_PARAMS = {"participant": "action.participant"}


class RequestGroupModel(TenantAuditMixin, Base):
    """FHIR R4 RequestGroup - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.request_group). Every other column and child
    table exists only because a FHIR R4 RequestGroup search parameter filters on it
    (https://www.hl7.org/fhir/R4/requestgroup.html#search) and is derived from `content` on
    every write by app.repository.request_group._indexer.

    Search parameter -> storage:
      status, intent, priority -> enums `request_group_status` / `..._intent` / `..._priority`
      authored         -> authored_start/_end (the half-open range `authoredOn` covers)
      group-identifier -> group_identifier_system/_value
      subject, patient -> subject_reference/_type/_id + subject_identifier_*
                          (`patient` is `subject` narrowed to Patients)
      encounter        -> encounter_*;  author -> author_*
      identifier       -> RequestGroupIdentifier
      code             -> RequestGroupToken
      participant, instantiates-canonical -> RequestGroupReference (told apart by `param`)
      instantiates-uri -> RequestGroupInstantiatesUri
      _id              -> request_group_id;  _lastUpdated -> updated_at/created_at

    R4's `participant` expression is `RequestGroup.action.participant`: the top-level actions
    only, so a participant of a nested `action.action` is stored but not searched. Everything
    without a parameter (`basedOn`, `replaces`, `reasonCode`, `reasonReference`, `note` and
    the rest of the action tree) lives only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "request_group"
    __table_args__ = (
        Index("ix_request_group_authored", "authored_start", "authored_end"),
        Index("ix_request_group_subject_type_id", "subject_type", "subject_id"),
        Index("ix_request_group_encounter_type_id", "encounter_type", "encounter_id"),
        Index("ix_request_group_author_type_id", "author_type", "author_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    request_group_id = Column(
        BigInteger,
        request_group_id_seq,
        server_default=request_group_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            RequestGroupStatus,
            name="request_group_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    intent = Column(
        Enum(
            RequestGroupIntent,
            name="request_group_intent",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    priority = Column(
        Enum(
            RequestGroupPriority,
            name="request_group_priority",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    authored_start = Column(DateTime(timezone=True), nullable=True)
    authored_end = Column(DateTime(timezone=True), nullable=True)
    group_identifier_system = Column(String, nullable=True)
    group_identifier_value = Column(String, nullable=True, index=True)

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

    # author (0..1)
    author_reference = Column(String, nullable=True)
    author_type = Column(String, nullable=True)
    author_id = Column(BigInteger, nullable=True)
    author_identifier_system = Column(String, nullable=True)
    author_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "RequestGroupIdentifier",
        back_populates="request_group",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "RequestGroupToken",
        back_populates="request_group",
        cascade="all, delete-orphan",
    )
    references = relationship(
        "RequestGroupReference",
        back_populates="request_group",
        cascade="all, delete-orphan",
    )
    instantiates_uris = relationship(
        "RequestGroupInstantiatesUri",
        back_populates="request_group",
        cascade="all, delete-orphan",
    )
