from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import (
    CoverageEligibilityResponseOutcome,
    CoverageEligibilityResponseStatus,
)

coverage_eligibility_response_id_seq = Sequence(
    "coverage_eligibility_response_pub_seq",
    start=680000,
    increment=1,
    metadata=Base.metadata,
)

# R4 targets of the reference search parameters.
PATIENT_TYPES = ("Patient",)
REQUEST_TYPES = ("CoverageEligibilityRequest",)
REQUESTOR_TYPES = ("Practitioner", "Organization", "PractitionerRole")
INSURER_TYPES = ("Organization",)


class CoverageEligibilityResponseModel(TenantAuditMixin, Base):
    """FHIR R4 CoverageEligibilityResponse - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.coverage_eligibility_response). Every other
    column and child table exists only because a FHIR R4 CoverageEligibilityResponse search
    parameter filters on it
    (https://www.hl7.org/fhir/R4/coverageeligibilityresponse.html#search) and is derived from
    `content` on every write by app.repository.coverage_eligibility_response._indexer.

    Search parameter -> storage:
      status      -> status (enum `coverage_eligibility_response_status`)
      outcome     -> outcome (enum `coverage_eligibility_response_outcome`)
      disposition -> disposition / disposition_norm
      created     -> created_start/_end (the half-open range the dateTime covers)
      patient     -> patient_reference/_type/_id + patient_identifier_*
      request     -> request_reference/_type/_id + request_identifier_*
      requestor   -> requestor_reference/_type/_id + requestor_identifier_*
      insurer     -> insurer_reference/_type/_id + insurer_identifier_*
      identifier  -> CoverageEligibilityResponseIdentifier
      _id         -> coverage_eligibility_response_id;  _lastUpdated -> updated_at/created_at

    R4 defines no search parameter for `purpose`, `serviced[x]`, `insurance`, `preAuthRef`,
    `form` or `error`; they live only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "coverage_eligibility_response"
    __table_args__ = (
        # explicit: the automatic name would pass Postgres's 63-character identifier limit
        Index(
            "ix_coverage_eligibility_response_public_id",
            "coverage_eligibility_response_id",
            unique=True,
        ),
        Index(
            "ix_coverage_eligibility_response_created",
            "created_start",
            "created_end",
        ),
        Index(
            "ix_coverage_eligibility_response_disposition_norm",
            "disposition_norm",
            postgresql_ops={"disposition_norm": "text_pattern_ops"},
        ),
        Index(
            "ix_coverage_eligibility_response_patient_type_id",
            "patient_type",
            "patient_id",
        ),
        Index(
            "ix_coverage_eligibility_response_request_type_id",
            "request_type",
            "request_id",
        ),
        Index(
            "ix_coverage_eligibility_response_requestor_type_id",
            "requestor_type",
            "requestor_id",
        ),
        Index(
            "ix_coverage_eligibility_response_insurer_type_id",
            "insurer_type",
            "insurer_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    coverage_eligibility_response_id = Column(
        BigInteger,
        coverage_eligibility_response_id_seq,
        server_default=coverage_eligibility_response_id_seq.next_value(),
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            CoverageEligibilityResponseStatus,
            name="coverage_eligibility_response_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    outcome = Column(
        Enum(
            CoverageEligibilityResponseOutcome,
            name="coverage_eligibility_response_outcome",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
    )
    disposition = Column(String, nullable=True)
    disposition_norm = Column(String, nullable=True)
    # not `created_at` (the row's own audit column): the resource's `created` element
    created_start = Column(DateTime(timezone=True), nullable=True)
    created_end = Column(DateTime(timezone=True), nullable=True)

    # patient (1..1)
    patient_reference = Column(String, nullable=True)
    patient_type = Column(String, nullable=True)
    patient_id = Column(BigInteger, nullable=True)
    patient_identifier_system = Column(String, nullable=True)
    patient_identifier_value = Column(String, nullable=True)

    # request (1..1)
    request_reference = Column(String, nullable=True)
    request_type = Column(String, nullable=True)
    request_id = Column(BigInteger, nullable=True)
    request_identifier_system = Column(String, nullable=True)
    request_identifier_value = Column(String, nullable=True)

    # requestor (0..1)
    requestor_reference = Column(String, nullable=True)
    requestor_type = Column(String, nullable=True)
    requestor_id = Column(BigInteger, nullable=True)
    requestor_identifier_system = Column(String, nullable=True)
    requestor_identifier_value = Column(String, nullable=True)

    # insurer (1..1)
    insurer_reference = Column(String, nullable=True)
    insurer_type = Column(String, nullable=True)
    insurer_id = Column(BigInteger, nullable=True)
    insurer_identifier_system = Column(String, nullable=True)
    insurer_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "CoverageEligibilityResponseIdentifier",
        back_populates="response",
        cascade="all, delete-orphan",
    )
