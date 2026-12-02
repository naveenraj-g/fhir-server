"""The search-index child tables of Contract. Derived from ContractModel.content - never read
to build a response. No ForeignKey on a `reference_id` (the public id of another resource) and no
UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base

from .core import AUTHORITY_TYPES, DOMAIN_TYPES, SIGNER_TYPES, SUBJECT_TYPES

# Which search parameter a ContractReference row feeds, the element it is read from, and the
# resource types that element can point at. `patient` reads the `subject` rows that name a
# Patient, so it has no rows of its own.
REFERENCE_PARAMS = {
    "subject": "subject",
    "authority": "authority",
    "domain": "domain",
    "signer": "signer.party",
}
REFERENCE_TYPES = {
    "subject": SUBJECT_TYPES,
    "authority": AUTHORITY_TYPES,
    "domain": DOMAIN_TYPES,
    "signer": SIGNER_TYPES,
}


def _parent() -> Column:
    return Column(BigInteger, ForeignKey("contract.id"), nullable=False, index=True)


class ContractIdentifier(Base):
    """`identifier`: one row per `type.coding` of each identifier (one type-less row when it has
    no coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "contract_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    contract_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    contract = relationship("ContractModel", back_populates="identifiers")


class ContractReference(Base):
    """`subject`, `authority`, `domain` and `signer` (signer.party), told apart by `param`: one
    row per Reference that has a `reference` or an `identifier`. A versioned
    `Type/<id>/_history/<v>` is indexed under the resource."""

    __tablename__ = "contract_reference"
    __table_args__ = (
        Index(
            "ix_contract_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    contract_pk = _parent()
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    contract = relationship("ContractModel", back_populates="references")
