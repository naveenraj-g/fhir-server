from sqlalchemy import BigInteger, Column, ForeignKey, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


class DeviceUdi(Base):
    """Search index for the `udi-carrier` (`udiCarrier.carrierHRF`) and `udi-di`
    (`udiCarrier.deviceIdentifier`) string parameters: one row per `udiCarrier` entry that has
    either. Derived from DeviceModel.content - never read to build a response."""

    __tablename__ = "device_udi"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    device_pk = Column(BigInteger, ForeignKey("device.id"), nullable=False, index=True)
    carrier_hrf = Column(String, nullable=True)
    carrier_hrf_norm = Column(String, nullable=True)
    device_identifier = Column(String, nullable=True)
    device_identifier_norm = Column(String, nullable=True)

    device = relationship("DeviceModel", back_populates="udis")
