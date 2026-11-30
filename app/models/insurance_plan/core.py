from sqlalchemy import BigInteger, Column, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import InsurancePlanStatus

insurance_plan_id_seq = Sequence(
    "insurance_plan_pub_seq", start=360000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters.
ORGANIZATION_TYPES = ("Organization",)
ENDPOINT_TYPES = ("Endpoint",)


class InsurancePlanModel(TenantAuditMixin, Base):
    """FHIR R4 InsurancePlan - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.insurance_plan). Every other column and child
    table exists only because a FHIR R4 InsurancePlan search parameter filters on it
    (https://www.hl7.org/fhir/R4/insuranceplan.html#search) and is derived from `content` on
    every write by app.repository.insurance_plan._indexer.

    Search parameter -> storage:
      status          -> status (enum `insurance_plan_status`)
      name            -> name / name_norm and alias / alias_norm (`name | alias`)
      phonetic        -> name_phonetic (`name` only)
      owned-by        -> owned_by_reference/_type/_id + owned_by_identifier_*
      administered-by -> administered_by_*
      identifier      -> InsurancePlanIdentifier (the plan's own, not `plan.identifier`)
      type            -> InsurancePlanType (the resource's `type`, not `plan.type`)
      address*        -> InsurancePlanAddress (`contact.address`)
      endpoint        -> InsurancePlanEndpoint
      _id             -> insurance_plan_id;  _lastUpdated -> updated_at/created_at

    Everything else (`period`, `coverageArea`, `contact` apart from its address, `network`,
    `coverage`, `plan`) has no search parameter and lives only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "insurance_plan"
    __table_args__ = (
        Index(
            "ix_insurance_plan_name_norm",
            "name_norm",
            postgresql_ops={"name_norm": "text_pattern_ops"},
        ),
        Index("ix_insurance_plan_owned_by_type_id", "owned_by_type", "owned_by_id"),
        Index(
            "ix_insurance_plan_administered_by_type_id",
            "administered_by_type",
            "administered_by_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    insurance_plan_id = Column(
        BigInteger,
        insurance_plan_id_seq,
        server_default=insurance_plan_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            InsurancePlanStatus,
            name="insurance_plan_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    name = Column(String, nullable=True)
    name_norm = Column(String, nullable=True)
    # NULL (not an empty array) when there are no aliases, so `:missing` is a plain IS NULL.
    alias = Column(ARRAY(String), nullable=True)
    alias_norm = Column(ARRAY(String), nullable=True)
    # Soundex code of every word in `name`, space-padded - see app.core.phonetic.
    name_phonetic = Column(String, nullable=True)

    # ownedBy (0..1)
    owned_by_reference = Column(String, nullable=True)
    owned_by_type = Column(String, nullable=True)
    owned_by_id = Column(BigInteger, nullable=True)
    owned_by_identifier_system = Column(String, nullable=True)
    owned_by_identifier_value = Column(String, nullable=True)

    # administeredBy (0..1)
    administered_by_reference = Column(String, nullable=True)
    administered_by_type = Column(String, nullable=True)
    administered_by_id = Column(BigInteger, nullable=True)
    administered_by_identifier_system = Column(String, nullable=True)
    administered_by_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "InsurancePlanIdentifier",
        back_populates="insurance_plan",
        cascade="all, delete-orphan",
    )
    types = relationship(
        "InsurancePlanType",
        back_populates="insurance_plan",
        cascade="all, delete-orphan",
    )
    addresses = relationship(
        "InsurancePlanAddress",
        back_populates="insurance_plan",
        cascade="all, delete-orphan",
    )
    endpoints = relationship(
        "InsurancePlanEndpoint",
        back_populates="insurance_plan",
        cascade="all, delete-orphan",
    )
