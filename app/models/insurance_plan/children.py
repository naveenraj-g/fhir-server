"""The search-index child tables of InsurancePlan. Derived from InsurancePlanModel.content -
never read to build a response. No ForeignKey on a `reference_id` (the public id of another
resource) and no UniqueConstraint."""

from sqlalchemy import BigInteger, Column, Enum, ForeignKey, String
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.schemas.enums import AddressUse


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("insurance_plan.id"), nullable=False, index=True
    )


class InsurancePlanIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "insurance_plan_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    insurance_plan_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    insurance_plan = relationship("InsurancePlanModel", back_populates="identifiers")


class InsurancePlanType(Base):
    """`type`: one row per coding of InsurancePlan.type, plus a code-less row for a concept
    with only `text`."""

    __tablename__ = "insurance_plan_type"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    insurance_plan_pk = _parent()
    system = Column(String, nullable=True)
    code = Column(String, nullable=True, index=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    insurance_plan = relationship("InsurancePlanModel", back_populates="types")


class InsurancePlanAddress(Base):
    """`address`, `address-city`, `address-country`, `address-postalcode`, `address-state` and
    `address-use`: one row per `contact.address`, holding only the parts they match on, each as
    written and normalized (`*_norm`). `line` stays an array so each line is matched on its
    own."""

    __tablename__ = "insurance_plan_address"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    insurance_plan_pk = _parent()
    use = Column(Enum(AddressUse, name="address_use"), nullable=True)
    text = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)
    line = Column(ARRAY(String), nullable=True)
    line_norm = Column(ARRAY(String), nullable=True)
    city = Column(String, nullable=True)
    city_norm = Column(String, nullable=True)
    district = Column(String, nullable=True)
    district_norm = Column(String, nullable=True)
    state = Column(String, nullable=True)
    state_norm = Column(String, nullable=True)
    postal_code = Column(String, nullable=True)
    postal_code_norm = Column(String, nullable=True)
    country = Column(String, nullable=True)
    country_norm = Column(String, nullable=True)

    insurance_plan = relationship("InsurancePlanModel", back_populates="addresses")


class InsurancePlanEndpoint(Base):
    """`endpoint`: one row per InsurancePlan.endpoint that has a `reference` or an
    `identifier`."""

    __tablename__ = "insurance_plan_endpoint"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    insurance_plan_pk = _parent()
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True, index=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    insurance_plan = relationship("InsurancePlanModel", back_populates="endpoints")
