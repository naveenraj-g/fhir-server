from sqlalchemy import BigInteger, Column, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import DeviceMetricCategory

device_metric_id_seq = Sequence(
    "device_metric_pub_seq", start=780000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters.
SOURCE_TYPES = ("Device",)
PARENT_TYPES = ("Device",)


class DeviceMetricModel(TenantAuditMixin, Base):
    """FHIR R4 DeviceMetric - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.device_metric). Every other column and child
    table exists only because a FHIR R4 DeviceMetric search parameter filters on it
    (https://www.hl7.org/fhir/R4/devicemetric.html#search) and is derived from `content` on
    every write by app.repository.device_metric._indexer.

    Search parameter -> storage:
      category   -> category (enum `device_metric_category`)
      source     -> source_reference/_type/_id + source_identifier_*
      parent     -> parent_*
      identifier -> DeviceMetricIdentifier
      type       -> DeviceMetricToken
      _id        -> device_metric_id;  _lastUpdated -> updated_at/created_at

    Everything without a parameter (`unit`, `operationalStatus`, `color`, `measurementPeriod`,
    `calibration`) lives only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "device_metric"
    __table_args__ = (
        Index("ix_device_metric_source_type_id", "source_type", "source_id"),
        Index("ix_device_metric_parent_type_id", "parent_type", "parent_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    device_metric_id = Column(
        BigInteger,
        device_metric_id_seq,
        server_default=device_metric_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    category = Column(
        Enum(
            DeviceMetricCategory,
            name="device_metric_category",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )

    # source (0..1)
    source_reference = Column(String, nullable=True)
    source_type = Column(String, nullable=True)
    source_id = Column(BigInteger, nullable=True)
    source_identifier_system = Column(String, nullable=True)
    source_identifier_value = Column(String, nullable=True)

    # parent (0..1)
    parent_reference = Column(String, nullable=True)
    parent_type = Column(String, nullable=True)
    parent_id = Column(BigInteger, nullable=True)
    parent_identifier_system = Column(String, nullable=True)
    parent_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "DeviceMetricIdentifier",
        back_populates="device_metric",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "DeviceMetricToken",
        back_populates="device_metric",
        cascade="all, delete-orphan",
    )
