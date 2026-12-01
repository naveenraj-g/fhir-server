"""The search-index child table of VisionPrescription. Derived from VisionPrescriptionModel.content - never read
to build a response."""

from sqlalchemy import BigInteger, Column, ForeignKey, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("vision_prescription.id"), nullable=False, index=True
    )


class VisionPrescriptionIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "vision_prescription_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    vision_prescription_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    vision_prescription = relationship(
        "VisionPrescriptionModel", back_populates="identifiers"
    )
