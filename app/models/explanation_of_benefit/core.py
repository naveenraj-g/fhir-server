from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import ExplanationOfBenefitStatus

explanation_of_benefit_id_seq = Sequence(
    "explanation_of_benefit_pub_seq", start=720000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters.
PATIENT_TYPES = ("Patient",)
CLAIM_TYPES = ("Claim",)
ENTERER_TYPES = ("Practitioner", "PractitionerRole")
PROVIDER_TYPES = ("Practitioner", "Organization", "PractitionerRole")
FACILITY_TYPES = ("Location",)
PAYEE_TYPES = (
    "Practitioner",
    "Organization",
    "Patient",
    "PractitionerRole",
    "RelatedPerson",
)
CARE_TEAM_TYPES = ("Practitioner", "Organization", "PractitionerRole")
COVERAGE_TYPES = ("Coverage",)
ENCOUNTER_TYPES = ("Encounter",)
UDI_TYPES = ("Device",)


class ExplanationOfBenefitModel(TenantAuditMixin, Base):
    """FHIR R4 ExplanationOfBenefit - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.explanation_of_benefit). Every other column and
    child table exists only because a FHIR R4 ExplanationOfBenefit search parameter filters on
    it (https://www.hl7.org/fhir/R4/explanationofbenefit.html#search) and is derived from
    `content` on every write by app.repository.explanation_of_benefit._indexer.

    Search parameter -> storage:
      status         -> status (enum `explanation_of_benefit_status`)
      created        -> created_start/_end (the half-open range the dateTime covers)
      disposition    -> disposition / disposition_norm
      patient        -> patient_reference/_type/_id + patient_identifier_*
      claim          -> claim_*;  enterer -> enterer_*;  provider -> provider_*
      facility       -> facility_*
      payee          -> payee_* (payee.party)
      identifier     -> ExplanationOfBenefitIdentifier
      care-team,
      coverage,
      encounter,
      item-udi,
      detail-udi,
      subdetail-udi,
      procedure-udi  -> ExplanationOfBenefitReference (one shared table told apart by `param`:
                        careTeam.provider, insurance.coverage, item.encounter, item.udi,
                        item.detail.udi, item.detail.subDetail.udi, procedure.udi)
      _id            -> explanation_of_benefit_id;  _lastUpdated -> updated_at/created_at

    R4 defines no search parameter for `type`, `use`, `outcome`, `insurer`, `claimResponse`,
    the periods, `diagnosis`, the item amounts, `adjudication`, `total`, `payment`,
    `benefitBalance` and the rest, so they live only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "explanation_of_benefit"
    __table_args__ = (
        Index("ix_explanation_of_benefit_created", "created_start", "created_end"),
        Index(
            "ix_explanation_of_benefit_disposition_norm",
            "disposition_norm",
            postgresql_ops={"disposition_norm": "text_pattern_ops"},
        ),
        Index(
            "ix_explanation_of_benefit_patient_type_id", "patient_type", "patient_id"
        ),
        Index("ix_explanation_of_benefit_claim_type_id", "claim_type", "claim_id"),
        Index(
            "ix_explanation_of_benefit_enterer_type_id", "enterer_type", "enterer_id"
        ),
        Index(
            "ix_explanation_of_benefit_provider_type_id", "provider_type", "provider_id"
        ),
        Index(
            "ix_explanation_of_benefit_facility_type_id", "facility_type", "facility_id"
        ),
        Index("ix_explanation_of_benefit_payee_type_id", "payee_type", "payee_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    explanation_of_benefit_id = Column(
        BigInteger,
        explanation_of_benefit_id_seq,
        server_default=explanation_of_benefit_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            ExplanationOfBenefitStatus,
            name="explanation_of_benefit_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    # not `created_at` (the row's own audit column): the resource's `created` element
    created_start = Column(DateTime(timezone=True), nullable=True)
    created_end = Column(DateTime(timezone=True), nullable=True)
    disposition = Column(String, nullable=True)
    disposition_norm = Column(String, nullable=True)

    # patient (1..1)
    patient_reference = Column(String, nullable=True)
    patient_type = Column(String, nullable=True)
    patient_id = Column(BigInteger, nullable=True)
    patient_identifier_system = Column(String, nullable=True)
    patient_identifier_value = Column(String, nullable=True)

    # claim (0..1)
    claim_reference = Column(String, nullable=True)
    claim_type = Column(String, nullable=True)
    claim_id = Column(BigInteger, nullable=True)
    claim_identifier_system = Column(String, nullable=True)
    claim_identifier_value = Column(String, nullable=True)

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

    # facility (0..1)
    facility_reference = Column(String, nullable=True)
    facility_type = Column(String, nullable=True)
    facility_id = Column(BigInteger, nullable=True)
    facility_identifier_system = Column(String, nullable=True)
    facility_identifier_value = Column(String, nullable=True)

    # payee (payee.party, 0..1)
    payee_reference = Column(String, nullable=True)
    payee_type = Column(String, nullable=True)
    payee_id = Column(BigInteger, nullable=True)
    payee_identifier_system = Column(String, nullable=True)
    payee_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "ExplanationOfBenefitIdentifier",
        back_populates="benefit",
        cascade="all, delete-orphan",
    )
    references = relationship(
        "ExplanationOfBenefitReference",
        back_populates="benefit",
        cascade="all, delete-orphan",
    )
