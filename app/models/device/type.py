from sqlalchemy import BigInteger, Column, ForeignKey, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


class DeviceType(Base):
    """Search index for the `type` token parameter: one row per coding of Device.type, plus one
    code-less row for a concept with only `text`, so `type:text` still finds it. Derived from
    DeviceModel.content - never read to build a response."""

    __tablename__ = "device_type"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    device_pk = Column(BigInteger, ForeignKey("device.id"), nullable=False, index=True)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True, index=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    device = relationship("DeviceModel", back_populates="types")
