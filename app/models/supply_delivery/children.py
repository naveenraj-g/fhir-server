"""The search-index child tables of SupplyDelivery. Derived from SupplyDeliveryModel.content - never read
to build a response. No ForeignKey on a `reference_id` (the public id of another resource) and
no UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("supply_delivery.id"), nullable=False, index=True
    )


class SupplyDeliveryIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "supply_delivery_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    supply_delivery_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    supply_delivery = relationship("SupplyDeliveryModel", back_populates="identifiers")


class SupplyDeliveryReference(Base):
    """`receiver`, under `param`: one row per Reference that has a `reference` or an
    `identifier`. A versioned `Type/<id>/_history/<v>` is indexed under the resource."""

    __tablename__ = "supply_delivery_reference"
    __table_args__ = (
        Index(
            "ix_supply_delivery_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    supply_delivery_pk = _parent()
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    supply_delivery = relationship("SupplyDeliveryModel", back_populates="references")
