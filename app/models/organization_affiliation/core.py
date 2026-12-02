from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Index,
    Sequence,
    String,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

organization_affiliation_id_seq = Sequence(
    "organization_affiliation_pub_seq",
    start=870000,
    increment=1,
    metadata=Base.metadata,
)

# R4 target of the two organization columns (`organization`, `participatingOrganization`).
ORGANIZATION_TYPES = ("Organization",)


class OrganizationAffiliationModel(TenantAuditMixin, Base):
    """FHIR R4 OrganizationAffiliation - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.organization_affiliation). Every other column
    and child table exists only because a FHIR R4 OrganizationAffiliation search parameter
    filters on it (https://www.hl7.org/fhir/R4/organizationaffiliation.html#search) and is
    derived from `content` on every write by app.repository.organization_affiliation._indexer.

    Search parameter -> storage:
      active                     -> active (0..1, column)
      date                       -> period_start/_end (the half-open range `period` covers)
      primary-organization       -> organization_reference/_type/_id + organization_identifier_*
      participating-organization -> participating_organization_*
      identifier                 -> OrganizationAffiliationIdentifier
      telecom, phone, email      -> OrganizationAffiliationTelecom
      role (code), specialty     -> OrganizationAffiliationToken (`param` says which)
      network, location, service (healthcareService), endpoint
                                 -> OrganizationAffiliationReference (`param` says which)
      _id -> organization_affiliation_id;  _lastUpdated -> updated_at/created_at

    Everything without a parameter lives only in `content` (`extension`).

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "organization_affiliation"
    __table_args__ = (
        Index("ix_organization_affiliation_period", "period_start", "period_end"),
        Index(
            "ix_organization_affiliation_organization_type_id",
            "organization_type",
            "organization_id",
        ),
        Index(
            "ix_organization_affiliation_participating_type_id",
            "participating_organization_type",
            "participating_organization_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    organization_affiliation_id = Column(
        BigInteger,
        organization_affiliation_id_seq,
        server_default=organization_affiliation_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    active = Column(Boolean, nullable=True)
    period_start = Column(DateTime(timezone=True), nullable=True)
    period_end = Column(DateTime(timezone=True), nullable=True)

    # organization (0..1)
    organization_reference = Column(String, nullable=True)
    organization_type = Column(String, nullable=True)
    organization_id = Column(BigInteger, nullable=True)
    organization_identifier_system = Column(String, nullable=True)
    organization_identifier_value = Column(String, nullable=True)

    # participating_organization (0..1)
    participating_organization_reference = Column(String, nullable=True)
    participating_organization_type = Column(String, nullable=True)
    participating_organization_id = Column(BigInteger, nullable=True)
    participating_organization_identifier_system = Column(String, nullable=True)
    participating_organization_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "OrganizationAffiliationIdentifier",
        back_populates="organization_affiliation",
        cascade="all, delete-orphan",
    )
    telecoms = relationship(
        "OrganizationAffiliationTelecom",
        back_populates="organization_affiliation",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "OrganizationAffiliationToken",
        back_populates="organization_affiliation",
        cascade="all, delete-orphan",
    )
    references = relationship(
        "OrganizationAffiliationReference",
        back_populates="organization_affiliation",
        cascade="all, delete-orphan",
    )
