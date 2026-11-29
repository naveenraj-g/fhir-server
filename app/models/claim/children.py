"""The search-index child tables of Claim. Derived from ClaimModel.content - never read to build
a response. No ForeignKey on a `reference_id` (the public id of another resource) and no
UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base

from .core import CARE_TEAM_TYPES, ENCOUNTER_TYPES, UDI_TYPES

# Which search parameter a ClaimReference row feeds, the element it is read from, and the
# resource types that element can point at.
REFERENCE_PARAMS = {
    "care-team": "careTeam.provider",
    "encounter": "item.encounter",
    "item-udi": "item.udi",
    "detail-udi": "item.detail.udi",
    "subdetail-udi": "item.detail.subDetail.udi",
    "procedure-udi": "procedure.udi",
}
REFERENCE_TYPES = {
    "care-team": CARE_TEAM_TYPES,
    "encounter": ENCOUNTER_TYPES,
    "item-udi": UDI_TYPES,
    "detail-udi": UDI_TYPES,
    "subdetail-udi": UDI_TYPES,
    "procedure-udi": UDI_TYPES,
}


def _parent() -> Column:
    return Column(BigInteger, ForeignKey("claim.id"), nullable=False, index=True)


class ClaimIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "claim_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    claim_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    claim = relationship("ClaimModel", back_populates="identifiers")


class ClaimToken(Base):
    """`priority`: one row per coding, plus a code-less row for a concept with only `text`."""

    __tablename__ = "claim_token"
    __table_args__ = (Index("ix_claim_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    claim_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    claim = relationship("ClaimModel", back_populates="tokens")


class ClaimReference(Base):
    """The repeating reference parameters, told apart by `param`: one row per Reference that has
    a `reference` or an `identifier`. A versioned `Type/<id>/_history/<v>` is indexed under the
    resource."""

    __tablename__ = "claim_reference"
    __table_args__ = (
        Index(
            "ix_claim_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    claim_pk = _parent()
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    claim = relationship("ClaimModel", back_populates="references")
