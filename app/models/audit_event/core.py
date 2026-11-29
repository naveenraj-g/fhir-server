from sqlalchemy import BigInteger, Column, DateTime, Enum, Sequence
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin
from app.models.shared.resource_types import ANY_RESOURCE_TYPES

from .enums import AuditEventAction, AuditEventOutcome

audit_event_id_seq = Sequence(
    "audit_event_pub_seq", start=340000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters. `entity.what` is Reference(Any) (the shared
# tuple: `is_any()` checks identity).
AGENT_TYPES = (
    "Practitioner",
    "Organization",
    "Device",
    "Patient",
    "PractitionerRole",
    "RelatedPerson",
)
SOURCE_TYPES = AGENT_TYPES
ENTITY_TYPES = ANY_RESOURCE_TYPES


class AuditEventModel(TenantAuditMixin, Base):
    """FHIR R4 AuditEvent - content-based storage, like every other resource.

    **Append-only**: an audit record is created, read and searched, never patched or deleted (R4
    says servers would not generally accept update or delete, as that would compromise the
    integrity of the audit record), so `updated_by` / `updated_at` are never set.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.audit_event). Every other column and child
    table exists only because a FHIR R4 AuditEvent search parameter filters on it
    (https://www.hl7.org/fhir/R4/auditevent.html#search) and is derived from `content` on write
    by app.repository.audit_event._indexer.

    Search parameter -> storage:
      action, outcome    -> action / outcome (enums `audit_event_action` / `audit_event_outcome`)
      date               -> recorded
      type, subtype,
      agent-role, altid,
      site, entity-type,
      entity-role        -> AuditEventToken (one shared table, told apart by `param`;
                            `altid` and `site` are plain strings held as a code with no system)
      agent-name,
      address,
      entity-name        -> AuditEventString (one shared table, by `param`)
      agent, source,
      entity, patient    -> AuditEventReference (agent.who, source.observer, entity.what;
                            `patient` reads the agent and entity rows that name a Patient)
      policy             -> AuditEventPolicy (agent.policy)
      _id                -> audit_event_id;  _lastUpdated -> updated_at/created_at

    `period`, `outcomeDesc`, `purposeOfEvent`, `agent.requestor` / `.type` / `.location` /
    `.media` / `.network.type` / `.purposeOfUse`, `source.type`, `entity.lifecycle` /
    `.securityLabel` / `.description` / `.query` / `.detail` have no search parameter and live
    only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "audit_event"

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    audit_event_id = Column(
        BigInteger,
        audit_event_id_seq,
        server_default=audit_event_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    action = Column(
        Enum(
            AuditEventAction,
            name="audit_event_action",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
    )
    outcome = Column(
        Enum(
            AuditEventOutcome,
            name="audit_event_outcome",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
    )
    recorded = Column(DateTime(timezone=True), nullable=True, index=True)

    tokens = relationship(
        "AuditEventToken", back_populates="audit_event", cascade="all, delete-orphan"
    )
    strings = relationship(
        "AuditEventString", back_populates="audit_event", cascade="all, delete-orphan"
    )
    references = relationship(
        "AuditEventReference",
        back_populates="audit_event",
        cascade="all, delete-orphan",
    )
    policies = relationship(
        "AuditEventPolicy", back_populates="audit_event", cascade="all, delete-orphan"
    )
