from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin
from app.models.shared.resource_types import ANY_RESOURCE_TYPES

from .enums import DeviceRequestIntent, DeviceRequestStatus

device_request_id_seq = Sequence(
    "device_request_pub_seq", start=130000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters held on the row.
SUBJECT_TYPES = ("Group", "Device", "Patient", "Location")
ENCOUNTER_TYPES = ("Encounter",)
REQUESTER_TYPES = ("Practitioner", "Organization", "Device", "PractitionerRole")
PERFORMER_TYPES = (
    "Practitioner",
    "Organization",
    "CareTeam",
    "Device",
    "Patient",
    "HealthcareService",
    "PractitionerRole",
    "RelatedPerson",
)
DEVICE_TYPES = ("Device",)
# ... and of the repeating ones, held in DeviceRequestReference rows.
REFERENCE_TYPES = {
    "based-on": ANY_RESOURCE_TYPES,
    "prior-request": ANY_RESOURCE_TYPES,
    "insurance": ("ClaimResponse", "Coverage"),
    "instantiates-canonical": ("PlanDefinition", "ActivityDefinition"),
}
# search parameter -> element it reads (`instantiates-canonical` is declared on its own)
REFERENCE_PARAMS = {
    "based-on": "basedOn",
    "prior-request": "priorRequest",
    "insurance": "insurance",
}


class DeviceRequestModel(TenantAuditMixin, Base):
    """FHIR R4 DeviceRequest - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.device_request). Every other column and child
    table exists only because a FHIR R4 DeviceRequest search parameter filters on it
    (https://www.hl7.org/fhir/R4/devicerequest.html#search) and is derived from `content` on
    every write by app.repository.device_request._indexer.

    Search parameter -> storage:
      status, intent   -> status / intent (enums `device_request_status` / `..._intent`)
      authored-on      -> authored_start/_end (the half-open range the dateTime covers)
      event-date       -> event_start/_end (`occurrenceDateTime` or `occurrencePeriod`; R4's
                          expression leaves out a Timing)
      group-identifier -> group_identifier_system/_value
      subject, patient -> subject_reference/_type/_id + subject_identifier_*
                          (`patient` is `subject` narrowed to Patients)
      encounter        -> encounter_*;  requester -> requester_*;  performer -> performer_*
      device           -> device_* (`codeReference`)
      identifier       -> DeviceRequestIdentifier
      code             -> DeviceRequestToken (`codeCodeableConcept`)
      based-on, prior-request, insurance, instantiates-canonical
                       -> DeviceRequestReference (told apart by `param`)
      instantiates-uri -> DeviceRequestInstantiatesUri
      _id              -> device_request_id;  _lastUpdated -> updated_at/created_at

    Everything without a parameter (`priority`, `parameter`, `performerType`, `reasonCode`,
    `reasonReference`, `supportingInfo`, `note`, `relevantHistory`) lives only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "device_request"
    __table_args__ = (
        Index("ix_device_request_authored", "authored_start", "authored_end"),
        Index("ix_device_request_event", "event_start", "event_end"),
        Index("ix_device_request_subject_type_id", "subject_type", "subject_id"),
        Index("ix_device_request_encounter_type_id", "encounter_type", "encounter_id"),
        Index("ix_device_request_requester_type_id", "requester_type", "requester_id"),
        Index("ix_device_request_performer_type_id", "performer_type", "performer_id"),
        Index("ix_device_request_device_type_id", "device_type", "device_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    device_request_id = Column(
        BigInteger,
        device_request_id_seq,
        server_default=device_request_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            DeviceRequestStatus,
            name="device_request_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    intent = Column(
        Enum(
            DeviceRequestIntent,
            name="device_request_intent",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    authored_start = Column(DateTime(timezone=True), nullable=True)
    authored_end = Column(DateTime(timezone=True), nullable=True)
    event_start = Column(DateTime(timezone=True), nullable=True)
    event_end = Column(DateTime(timezone=True), nullable=True)
    group_identifier_system = Column(String, nullable=True)
    group_identifier_value = Column(String, nullable=True, index=True)

    # subject (1..1)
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

    # requester (0..1)
    requester_reference = Column(String, nullable=True)
    requester_type = Column(String, nullable=True)
    requester_id = Column(BigInteger, nullable=True)
    requester_identifier_system = Column(String, nullable=True)
    requester_identifier_value = Column(String, nullable=True)

    # performer (0..1)
    performer_reference = Column(String, nullable=True)
    performer_type = Column(String, nullable=True)
    performer_id = Column(BigInteger, nullable=True)
    performer_identifier_system = Column(String, nullable=True)
    performer_identifier_value = Column(String, nullable=True)

    # codeReference (0..1)
    device_reference = Column(String, nullable=True)
    device_type = Column(String, nullable=True)
    device_id = Column(BigInteger, nullable=True)
    device_identifier_system = Column(String, nullable=True)
    device_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "DeviceRequestIdentifier",
        back_populates="device_request",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "DeviceRequestToken",
        back_populates="device_request",
        cascade="all, delete-orphan",
    )
    references = relationship(
        "DeviceRequestReference",
        back_populates="device_request",
        cascade="all, delete-orphan",
    )
    instantiates_uris = relationship(
        "DeviceRequestInstantiatesUri",
        back_populates="device_request",
        cascade="all, delete-orphan",
    )
