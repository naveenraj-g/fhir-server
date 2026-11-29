from sqlalchemy import BigInteger, Column, ForeignKey, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


class _IdentifierColumns:
    """One row per identifier *per Identifier.type.coding* (one row with no type when it has no
    coded type), so `:of-type` matches type and value on the same row. No UniqueConstraint: R4
    does not require identifier uniqueness."""

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)


class SubstanceIdentifier(_IdentifierColumns, Base):
    """Search index for `identifier` (Substance.identifier). Derived from
    SubstanceModel.content - never read to build a response."""

    __tablename__ = "substance_identifier"

    substance_pk = Column(
        BigInteger, ForeignKey("substance.id"), nullable=False, index=True
    )

    substance = relationship("SubstanceModel", back_populates="identifiers")


class SubstanceContainerIdentifier(_IdentifierColumns, Base):
    """Search index for `container-identifier` (the identifier of every
    Substance.instance)."""

    __tablename__ = "substance_container_identifier"

    substance_pk = Column(
        BigInteger, ForeignKey("substance.id"), nullable=False, index=True
    )

    substance = relationship("SubstanceModel", back_populates="container_identifiers")
