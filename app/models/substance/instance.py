from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Index, Numeric, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


class SubstanceInstance(Base):
    """Search index for `expiry` and `quantity`: one row per Substance.instance that has an
    expiry or a quantity value. `expiry_start/_end` is the half-open range the dateTime covers
    at its written precision (matched with period_match); `quantity_*` is the instance's
    SimpleQuantity (matched with quantity_match, units compared as written). Derived from
    SubstanceModel.content - never read to build a response."""

    __tablename__ = "substance_instance"
    __table_args__ = (
        Index("ix_substance_instance_expiry", "expiry_start", "expiry_end"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    substance_pk = Column(
        BigInteger, ForeignKey("substance.id"), nullable=False, index=True
    )
    expiry_start = Column(DateTime(timezone=True), nullable=True)
    expiry_end = Column(DateTime(timezone=True), nullable=True)
    quantity_value = Column(Numeric, nullable=True, index=True)
    quantity_system = Column(String, nullable=True)
    quantity_code = Column(String, nullable=True)
    quantity_unit = Column(String, nullable=True)

    substance = relationship("SubstanceModel", back_populates="instances")
