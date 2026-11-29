from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import CoverageEligibilityRequestStatus

coverage_eligibility_request_id_seq = Sequence(
    "coverage_eligibility_request_pub_seq",
    start=670000,
    increment=1,
    metadata=Base.metadata,
)

# R4 targets of the reference search parameters.
PATIENT_TYPES = ("Patient",)
ENTERER_TYPES = ("Practitioner", "PractitionerRole")
PROVIDER_TYPES = ("Practitioner", "Organization", "PractitionerRole")
FACILITY_TYPES = ("Location",)


class CoverageEligibilityRequestModel(TenantAuditMixin, Base):
    """FHIR R4 CoverageEligibilityRequest - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.coverage_eligibility_request). Every other
    column and child table exists only because a FHIR R4 CoverageEligibilityRequest search
    parameter filters on it
    (https://www.hl7.org/fhir/R4/coverageeligibilityrequest.html#search) and is derived from
    `content` on every write by app.repository.coverage_eligibility_request._indexer.

    Search parameter -> storage:
      status     -> status (enum `coverage_eligibility_request_status`)
      created    -> created_start/_end (the half-open range the dateTime covers)
      patient    -> patient_reference/_type/_id + patient_identifier_*
      enterer    -> enterer_reference/_type/_id + enterer_identifier_*
      provider   -> provider_reference/_type/_id + provider_identifier_*
      facility   -> facility_reference/_type/_id + facility_identifier_*
      identifier -> CoverageEligibilityRequestIdentifier
      _id        -> coverage_eligibility_request_id;  _lastUpdated -> updated_at/created_at

    R4 defines no search parameter for `purpose`, `priority`, `serviced[x]`, `insurer`,
    `supportingInfo`, `insurance` or `item`; they live only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "coverage_eligibility_request"
    __table_args__ = (
        Index(
            "ix_coverage_eligibility_request_created",
            "created_start",
            "created_end",
        ),
        Index(
            "ix_coverage_eligibility_request_patient_type_id",
            "patient_type",
            "patient_id",
        ),
        Index(
            "ix_coverage_eligibility_request_enterer_type_id",
            "enterer_type",
            "enterer_id",
        ),
        Index(
            "ix_coverage_eligibility_request_provider_type_id",
            "provider_type",
            "provider_id",
        ),
        Index(
            "ix_coverage_eligibility_request_facility_type_id",
            "facility_type",
            "facility_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    coverage_eligibility_request_id = Column(
        BigInteger,
        coverage_eligibility_request_id_seq,
        server_default=coverage_eligibility_request_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            CoverageEligibilityRequestStatus,
            name="coverage_eligibility_request_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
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

    # provider (0..1)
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

    identifiers = relationship(
        "CoverageEligibilityRequestIdentifier",
        back_populates="request",
        cascade="all, delete-orphan",
    )
