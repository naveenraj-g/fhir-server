from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


class DeviceName(Base):
    """Search index for the `device-name` string parameter. R4 reads three places with it, so
    each value found gives one row: every `deviceName.name`, every `type.coding.display` and
    `type.text`. Derived from DeviceModel.content - never read to build a response."""

    __tablename__ = "device_search_name"
    __table_args__ = (
        Index(
            "ix_device_search_name_name_norm",
            "name_norm",
            postgresql_ops={"name_norm": "text_pattern_ops"},
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    device_pk = Column(BigInteger, ForeignKey("device.id"), nullable=False, index=True)
    name = Column(String, nullable=True)
    name_norm = Column(String, nullable=True)

    device = relationship("DeviceModel", back_populates="names")
