from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


class SubstanceReference(Base):
    """Search index for `substance-reference`: one row per `ingredient.substanceReference` that
    has a `reference` or an `identifier`. `reference_type` / `reference_id` are filled for a
    relative `Substance/<id>`; an absolute URL stays in `reference_reference`. No ForeignKey on
    `reference_id` (the public id of another resource)."""

    __tablename__ = "substance_reference"
    __table_args__ = (
        Index("ix_substance_reference_type_id", "reference_type", "reference_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    substance_pk = Column(
        BigInteger, ForeignKey("substance.id"), nullable=False, index=True
    )
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    substance = relationship("SubstanceModel", back_populates="references")
