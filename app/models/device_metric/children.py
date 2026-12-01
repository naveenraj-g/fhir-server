"""The search-index child tables of DeviceMetric. Derived from DeviceMetricModel.content - never read
to build a response. No UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("device_metric.id"), nullable=False, index=True
    )


class DeviceMetricIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "device_metric_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    device_metric_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    device_metric = relationship("DeviceMetricModel", back_populates="identifiers")


class DeviceMetricToken(Base):
    """`type`, under `param`: one row per coding, plus a code-less row for a concept with only
    `text`."""

    __tablename__ = "device_metric_token"
    __table_args__ = (Index("ix_device_metric_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    device_metric_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    device_metric = relationship("DeviceMetricModel", back_populates="tokens")
