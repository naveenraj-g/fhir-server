from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import ClaimStatus, ClaimUse

claim_id_seq = Sequence(
    "claim_pub_seq", start=170000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters.
PATIENT_TYPES = ("Patient",)
ENTERER_TYPES = ("Practitioner", "PractitionerRole")
PROVIDER_TYPES = ("Practitioner", "Organization", "PractitionerRole")
INSURER_TYPES = ("Organization",)
FACILITY_TYPES = ("Location",)
PAYEE_TYPES = (
    "Practitioner",
    "Organization",
    "Patient",
    "PractitionerRole",
    "RelatedPerson",
)
CARE_TEAM_TYPES = ("Practitioner", "Organization", "PractitionerRole")
ENCOUNTER_TYPES = ("Encounter",)
UDI_TYPES = ("Device",)


class ClaimModel(TenantAuditMixin, Base):
    """FHIR R4 Claim - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.claim). Every other column and child table
    exists only because a FHIR R4 Claim search parameter filters on it
    (https://www.hl7.org/fhir/R4/claim.html#search) and is derived from `content` on every write
    by app.repository.claim._indexer.

    Search parameter -> storage:
      status, use    -> status / use (enums `claim_status` / `claim_use`)
      created        -> created_start/_end (the half-open range the dateTime covers)
      patient        -> patient_reference/_type/_id + patient_identifier_*
      enterer        -> enterer_*;  provider -> provider_*;  insurer -> insurer_*
      facility       -> facility_*
      payee          -> payee_* (payee.party)
      identifier     -> ClaimIdentifier
      priority       -> ClaimToken
      care-team,
      encounter,
      item-udi,
      detail-udi,
      subdetail-udi,
      procedure-udi  -> ClaimReference (one shared table told apart by `param`: careTeam.provider,
                        item.encounter, item.udi, item.detail.udi, item.detail.subDetail.udi,
                        procedure.udi)
      _id            -> claim_id;  _lastUpdated -> updated_at/created_at

    Everything else (`type`, `billablePeriod`, `related`, `prescription`, `supportingInfo`,
    `diagnosis`, `insurance`, `accident`, the item amounts, `total`) has no search parameter and
    lives only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "claim"
    __table_args__ = (
        Index("ix_claim_created", "created_start", "created_end"),
        Index("ix_claim_patient_type_id", "patient_type", "patient_id"),
        Index("ix_claim_enterer_type_id", "enterer_type", "enterer_id"),
        Index("ix_claim_provider_type_id", "provider_type", "provider_id"),
        Index("ix_claim_insurer_type_id", "insurer_type", "insurer_id"),
        Index("ix_claim_facility_type_id", "facility_type", "facility_id"),
        Index("ix_claim_payee_type_id", "payee_type", "payee_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    claim_id = Column(
        BigInteger,
        claim_id_seq,
        server_default=claim_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            ClaimStatus,
            name="claim_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    use = Column(
        Enum(
            ClaimUse, name="claim_use", values_callable=lambda e: [m.value for m in e]
        ),
        nullable=True,
    )
    # not `created_at` (the row's own audit column): the resource's `created` element
    created_start = Column(DateTime(timezone=True), nullable=True)
    created_end = Column(DateTime(timezone=True), nullable=True)

    # patient (1..1)
    patient_reference = Column(String, nullable=True)
    patient_type = Column(String, nullable=True)
    patient_id = Column(BigInteger, nullable=True)
    patient_identifier_system = Column(String, nullable=True)
    patient_identifier_value = Column(String, nullable=True)

    # enterer (0..1)
    enterer_reference = Column(String, nullable=True)
    enterer_type = Column(String, nullable=True)
    enterer_id = Column(BigInteger, nullable=True)
    enterer_identifier_system = Column(String, nullable=True)
    enterer_identifier_value = Column(String, nullable=True)

    # provider (1..1)
    provider_reference = Column(String, nullable=True)
    provider_type = Column(String, nullable=True)
    provider_id = Column(BigInteger, nullable=True)
    provider_identifier_system = Column(String, nullable=True)
    provider_identifier_value = Column(String, nullable=True)

    # insurer (0..1)
    insurer_reference = Column(String, nullable=True)
    insurer_type = Column(String, nullable=True)
    insurer_id = Column(BigInteger, nullable=True)
    insurer_identifier_system = Column(String, nullable=True)
    insurer_identifier_value = Column(String, nullable=True)

    # facility (0..1)
    facility_reference = Column(String, nullable=True)
    facility_type = Column(String, nullable=True)
    facility_id = Column(BigInteger, nullable=True)
    facility_identifier_system = Column(String, nullable=True)
    facility_identifier_value = Column(String, nullable=True)

    # payee.party (0..1)
    payee_reference = Column(String, nullable=True)
    payee_type = Column(String, nullable=True)
    payee_id = Column(BigInteger, nullable=True)
    payee_identifier_system = Column(String, nullable=True)
    payee_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "ClaimIdentifier", back_populates="claim", cascade="all, delete-orphan"
    )
    tokens = relationship(
        "ClaimToken", back_populates="claim", cascade="all, delete-orphan"
    )
    references = relationship(
        "ClaimReference", back_populates="claim", cascade="all, delete-orphan"
    )
