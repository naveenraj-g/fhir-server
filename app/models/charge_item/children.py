"""The search-index child tables of ChargeItem. Derived from ChargeItemModel.content - never read
to build a response. No ForeignKey on a `reference_id` (the public id of another resource) and
no UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base

from .core import ACCOUNT_TYPES, ACTOR_TYPES, SERVICE_TYPES

# Which search parameter a ChargeItemReference row feeds, the element it is read from, and the
# resource types that element can point at.
REFERENCE_PARAMS = {
    "account": "account",
    "performer-actor": "performer.actor",
    "service": "service",
}
REFERENCE_TYPES = {
    "account": ACCOUNT_TYPES,
    "performer-actor": ACTOR_TYPES,
    "service": SERVICE_TYPES,
}


def _parent() -> Column:
    return Column(BigInteger, ForeignKey("charge_item.id"), nullable=False, index=True)


class ChargeItemIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "charge_item_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    charge_item_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    charge_item = relationship("ChargeItemModel", back_populates="identifiers")


class ChargeItemToken(Base):
    """`code` and `performer-function`, told apart by `param`: one row per coding, plus a
    code-less row for a concept with only `text`."""

    __tablename__ = "charge_item_token"
    __table_args__ = (Index("ix_charge_item_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    charge_item_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    charge_item = relationship("ChargeItemModel", back_populates="tokens")


class ChargeItemReference(Base):
    """`account`, `performer-actor` and `service`, told apart by `param`: one row per Reference
    that has a `reference` or an `identifier`. A versioned `Type/<id>/_history/<v>` is indexed
    under the resource."""

    __tablename__ = "charge_item_reference"
    __table_args__ = (
        Index(
            "ix_charge_item_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    charge_item_pk = _parent()
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    charge_item = relationship("ChargeItemModel", back_populates="references")
