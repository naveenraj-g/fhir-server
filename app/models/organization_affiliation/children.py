"""The search-index child tables of OrganizationAffiliation. Derived from
OrganizationAffiliationModel.content - never read to build a response. The parent column is
`affiliation_pk` (not `organization_affiliation_pk`) to keep index names under Postgres's
63-character limit. No ForeignKey on a `reference_id` (the public id of another resource) and no
UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base

# search parameter -> (element it reads, the type a relative reference must name)
REFERENCE_PARAMS = {
    "network": ("network", "Organization"),
    "location": ("location", "Location"),
    "service": ("healthcareService", "HealthcareService"),
    "endpoint": ("endpoint", "Endpoint"),
}
# search parameter -> the CodeableConcept element it reads
TOKEN_PARAMS = {"role": "code", "specialty": "specialty"}


def _parent() -> Column:
    return Column(
        BigInteger,
        ForeignKey("organization_affiliation.id"),
        nullable=False,
        index=True,
    )


class OrganizationAffiliationIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "organization_affiliation_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    affiliation_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    organization_affiliation = relationship(
        "OrganizationAffiliationModel", back_populates="identifiers"
    )


class OrganizationAffiliationTelecom(Base):
    """`telecom`, `phone` and `email`: one row per ContactPoint that has a value. R4 searches a
    ContactPoint as a token: the code is matched against `value`, the optional system part of
    `system|code` against `use`; `phone` / `email` also require `system` to be that kind."""

    __tablename__ = "organization_affiliation_telecom"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    affiliation_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    use = Column(String, nullable=True)

    organization_affiliation = relationship(
        "OrganizationAffiliationModel", back_populates="telecoms"
    )


class OrganizationAffiliationToken(Base):
    """`role` (`code`) and `specialty`, under `param`: one row per coding, plus a code-less row
    for a concept with only `text`."""

    __tablename__ = "organization_affiliation_token"
    __table_args__ = (
        Index("ix_organization_affiliation_token_param_code", "param", "code"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    affiliation_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    organization_affiliation = relationship(
        "OrganizationAffiliationModel", back_populates="tokens"
    )


class OrganizationAffiliationReference(Base):
    """`network`, `location`, `service` and `endpoint`, under `param`: one row per Reference that
    has a `reference` or an `identifier`. `reference_type` is a plain string; a versioned
    `Type/<id>/_history/<v>` is indexed under the resource."""

    __tablename__ = "organization_affiliation_reference"
    __table_args__ = (
        Index(
            "ix_organization_affiliation_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    affiliation_pk = _parent()
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    organization_affiliation = relationship(
        "OrganizationAffiliationModel", back_populates="references"
    )
