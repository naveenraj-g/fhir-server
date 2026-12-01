"""The search-index child tables of NutritionOrder. Derived from NutritionOrderModel.content - never read
to build a response. No ForeignKey on a `reference_id` (the public id of another resource) and
no UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("nutrition_order.id"), nullable=False, index=True
    )


class NutritionOrderIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "nutrition_order_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    nutrition_order_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    nutrition_order = relationship("NutritionOrderModel", back_populates="identifiers")


class NutritionOrderToken(Base):
    """`additive`, `formula`, `oraldiet` and `supplement`, told apart by `param`: one row per
    coding, plus a code-less row for a concept with only `text`."""

    __tablename__ = "nutrition_order_token"
    __table_args__ = (Index("ix_nutrition_order_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    nutrition_order_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    nutrition_order = relationship("NutritionOrderModel", back_populates="tokens")


class NutritionOrderReference(Base):
    """`instantiates-canonical`, under `param`: one row per canonical URL, held as the
    `reference`. A relative `Type/<id>` is also resolved into the type and id columns."""

    __tablename__ = "nutrition_order_reference"
    __table_args__ = (
        Index(
            "ix_nutrition_order_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    nutrition_order_pk = _parent()
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    nutrition_order = relationship("NutritionOrderModel", back_populates="references")


class NutritionOrderInstantiatesUri(Base):
    """`instantiates-uri`: one row per URI."""

    __tablename__ = "nutrition_order_instantiates_uri"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    nutrition_order_pk = _parent()
    uri = Column(String, nullable=False, index=True)

    nutrition_order = relationship(
        "NutritionOrderModel", back_populates="instantiates_uris"
    )
