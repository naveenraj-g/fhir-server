"""The search-index child tables of DeviceDefinition. Derived from DeviceDefinitionModel.content -
never read to build a response. No UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("device_definition.id"), nullable=False, index=True
    )


class DeviceDefinitionIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "device_definition_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    device_definition_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    device_definition = relationship(
        "DeviceDefinitionModel", back_populates="identifiers"
    )


class DeviceDefinitionType(Base):
    """`type` (0..1 CodeableConcept): one row per coding, plus a code-less row for a concept
    with only `text`."""

    __tablename__ = "device_definition_type"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    device_definition_pk = _parent()
    system = Column(String, nullable=True)
    code = Column(String, nullable=True, index=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    device_definition = relationship("DeviceDefinitionModel", back_populates="types")
