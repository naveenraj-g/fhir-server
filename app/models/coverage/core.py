from sqlalchemy import BigInteger, Column, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import CoverageStatus

coverage_id_seq = Sequence(
    "coverage_pub_seq", start=240000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters.
BENEFICIARY_TYPES = ("Patient",)
SUBSCRIBER_TYPES = ("Patient", "RelatedPerson")
POLICY_HOLDER_TYPES = ("Patient", "RelatedPerson", "Organization")
PAYOR_TYPES = ("Organization", "Patient", "RelatedPerson")


class CoverageModel(TenantAuditMixin, Base):
    """FHIR R4 Coverage - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.coverage). Every other column and child table
    exists only because a FHIR R4 Coverage search parameter filters on it
    (https://www.hl7.org/fhir/R4/coverage.html#search) and is derived from `content` on every
    write by app.repository.coverage._indexer.

    Search parameter -> storage:
      status               -> status (enum `coverage_status`)
      dependent            -> dependent / dependent_norm
      beneficiary, patient -> beneficiary_reference/_type/_id + beneficiary_identifier_*
                              (both read the same element)
      subscriber           -> subscriber_reference/_type/_id + subscriber_identifier_*
      policy-holder        -> policy_holder_reference/_type/_id + policy_holder_identifier_*
      payor                -> CoveragePayor (one row per payor)
      identifier           -> CoverageIdentifier
      type, class-type     -> CoverageToken (one shared table, told apart by `param`)
      class-value          -> CoverageClassValue (class.value)
      _id                  -> coverage_id;  _lastUpdated -> updated_at/created_at

    `subscriberId`, `relationship`, `period`, `class.name`, `order`, `network`,
    `costToBeneficiary`, `subrogation` and `contract` have no search parameter and live only in
    `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "coverage"
    __table_args__ = (
        Index("ix_coverage_beneficiary_type_id", "beneficiary_type", "beneficiary_id"),
        Index("ix_coverage_subscriber_type_id", "subscriber_type", "subscriber_id"),
        Index(
            "ix_coverage_policy_holder_type_id",
            "policy_holder_type",
            "policy_holder_id",
        ),
        Index(
            "ix_coverage_dependent_norm",
            "dependent_norm",
            postgresql_ops={"dependent_norm": "text_pattern_ops"},
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    coverage_id = Column(
        BigInteger,
        coverage_id_seq,
        server_default=coverage_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            CoverageStatus,
            name="coverage_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    dependent = Column(String, nullable=True)
    dependent_norm = Column(String, nullable=True)

    # beneficiary (1..1; Patient)
    beneficiary_reference = Column(String, nullable=True)
    beneficiary_type = Column(String, nullable=True)
    beneficiary_id = Column(BigInteger, nullable=True)
    beneficiary_identifier_system = Column(String, nullable=True)
    beneficiary_identifier_value = Column(String, nullable=True)

    # subscriber (0..1)
    subscriber_reference = Column(String, nullable=True)
    subscriber_type = Column(String, nullable=True)
    subscriber_id = Column(BigInteger, nullable=True)
    subscriber_identifier_system = Column(String, nullable=True)
    subscriber_identifier_value = Column(String, nullable=True)

    # policyHolder (0..1)
    policy_holder_reference = Column(String, nullable=True)
    policy_holder_type = Column(String, nullable=True)
    policy_holder_id = Column(BigInteger, nullable=True)
    policy_holder_identifier_system = Column(String, nullable=True)
    policy_holder_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "CoverageIdentifier", back_populates="coverage", cascade="all, delete-orphan"
    )
    tokens = relationship(
        "CoverageToken", back_populates="coverage", cascade="all, delete-orphan"
    )
    payors = relationship(
        "CoveragePayor", back_populates="coverage", cascade="all, delete-orphan"
    )
    class_values = relationship(
        "CoverageClassValue", back_populates="coverage", cascade="all, delete-orphan"
    )
