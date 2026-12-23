"""The search-index child tables of ChargeItemDefinition. Derived from the row's `content` -
never read to build a response. No UniqueConstraint.

The parent column is `definition_pk`: the full resource name would make index names close to
Postgres's 63-character limit."""

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(
        BigInteger,
        ForeignKey("charge_item_definition.id"),
        nullable=False,
        index=True,
    )


class ChargeItemDefinitionIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "charge_item_definition_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    definition_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    definition = relationship("ChargeItemDefinitionModel", back_populates="identifiers")


class ChargeItemDefinitionToken(Base):
    """`jurisdiction`, `context-type` and `context`, told apart by `param`. `slot` is the
    useContext a `context-type` / `context` row came from (0 otherwise), which is what lets the
    composites pair a code with the value of the same useContext."""

    __tablename__ = "charge_item_definition_token"
    __table_args__ = (
        Index("ix_charge_item_definition_token_param_code", "param", "code"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    definition_pk = _parent()
    param = Column(String, nullable=False)
    slot = Column(Integer, nullable=False, default=0)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    definition = relationship("ChargeItemDefinitionModel", back_populates="tokens")


class ChargeItemDefinitionContextQuantity(Base):
    """`context-quantity`: one row per useContext whose value is a Quantity (low == high) or a
    Range (an open end is NULL)."""

    __tablename__ = "charge_item_definition_context_quantity"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    definition_pk = _parent()
    slot = Column(Integer, nullable=False, default=0)
    quantity_low = Column(Numeric, nullable=True)
    quantity_high = Column(Numeric, nullable=True)
    quantity_system = Column(String, nullable=True)
    quantity_code = Column(String, nullable=True)
    quantity_unit = Column(String, nullable=True)

    definition = relationship(
        "ChargeItemDefinitionModel", back_populates="context_quantities"
    )


class ChargeItemDefinitionApplicability(Base):
    """`effective`: one row per `applicability` entry that has an `effectivePeriod`, the half-open
    range [start, end) the period covers (NULL = open), so each period is matched on its own."""

    __tablename__ = "charge_item_definition_applicability"
    __table_args__ = (
        Index(
            "ix_charge_item_definition_applicability_effective",
            "effective_start",
            "effective_end",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    definition_pk = _parent()
    effective_start = Column(DateTime(timezone=True), nullable=True)
    effective_end = Column(DateTime(timezone=True), nullable=True)

    definition = relationship(
        "ChargeItemDefinitionModel", back_populates="applicabilities"
    )


class ChargeItemDefinitionInstance(Base):
    """`instance`: one row per `instance` Reference that has a `reference` or an `identifier`. The
    resolved type is a plain string (the element allows seven resource types); a versioned
    `Type/<id>/_history/<v>` is indexed under the resource. No ForeignKey on `reference_id` (the
    public id of another resource)."""

    __tablename__ = "charge_item_definition_instance"
    __table_args__ = (
        Index(
            "ix_charge_item_definition_instance_type_id",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    definition_pk = _parent()
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    definition = relationship("ChargeItemDefinitionModel", back_populates="instances")
