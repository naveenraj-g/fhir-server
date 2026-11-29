from sqlalchemy import BigInteger, Column, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import DeviceStatus

device_id_seq = Sequence(
    "device_pub_seq", start=630000, increment=1, metadata=Base.metadata
)

# The R4 targets of the three 0..1 reference elements held as columns.
PATIENT_TYPES = ("Patient",)
OWNER_TYPES = ("Organization",)
LOCATION_TYPES = ("Location",)


class DeviceModel(TenantAuditMixin, Base):
    """FHIR R4 Device - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.device). Every other column exists only because
    a FHIR R4 Device search parameter filters on it
    (https://www.hl7.org/fhir/R4/device.html#search) and is derived from `content` on every write
    by app.repository.device._indexer.

    Search parameter -> storage:
      status        -> status (the Postgres enum `device_status`, required binding)
      manufacturer  -> manufacturer / manufacturer_norm
      model         -> model_number / model_number_norm (`modelNumber`)
      url           -> url
      patient       -> patient_reference/_type/_id + patient_identifier_* (0..1 Reference(Patient))
      organization  -> owner_reference/_type/_id + owner_identifier_* (`owner`, 0..1
                       Reference(Organization))
      location      -> location_reference/_type/_id + location_identifier_* (0..1
                       Reference(Location))
      identifier    -> DeviceIdentifier (0..*)
      type          -> DeviceType (one row per coding of the 0..1 `type`)
      device-name   -> DeviceName (`deviceName.name`, `type.coding.display` and `type.text`)
      udi-carrier,
      udi-di        -> DeviceUdi (one row per `udiCarrier`: carrierHRF and deviceIdentifier)
      _id           -> device_id;  _lastUpdated -> updated_at/created_at

    Everything else (definition, statusReason, distinctIdentifier, manufactureDate,
    expirationDate, lotNumber, serialNumber, partNumber, specialization, version, property,
    contact, note, safety, parent, extension, ...) lives only in `content`.

    All index columns are nullable. No `user_id`: a Device is a shared tenant-level entity. No
    DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "device"
    __table_args__ = (
        Index(
            "ix_device_manufacturer_norm",
            "manufacturer_norm",
            postgresql_ops={"manufacturer_norm": "text_pattern_ops"},
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    device_id = Column(
        BigInteger,
        device_id_seq,
        server_default=device_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            DeviceStatus,
            name="device_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    manufacturer = Column(String, nullable=True)
    manufacturer_norm = Column(String, nullable=True)
    model_number = Column(String, nullable=True)
    model_number_norm = Column(String, nullable=True)
    url = Column(String, nullable=True, index=True)

    # patient (0..1 Reference(Patient))
    patient_reference = Column(String, nullable=True)
    patient_type = Column(String, nullable=True)
    patient_id = Column(BigInteger, nullable=True, index=True)
    patient_identifier_system = Column(String, nullable=True)
    patient_identifier_value = Column(String, nullable=True)

    # owner (0..1 Reference(Organization)), searched as `organization`
    owner_reference = Column(String, nullable=True)
    owner_type = Column(String, nullable=True)
    owner_id = Column(BigInteger, nullable=True, index=True)
    owner_identifier_system = Column(String, nullable=True)
    owner_identifier_value = Column(String, nullable=True)

    # location (0..1 Reference(Location))
    location_reference = Column(String, nullable=True)
    location_type = Column(String, nullable=True)
    location_id = Column(BigInteger, nullable=True, index=True)
    location_identifier_system = Column(String, nullable=True)
    location_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "DeviceIdentifier", back_populates="device", cascade="all, delete-orphan"
    )
    types = relationship(
        "DeviceType", back_populates="device", cascade="all, delete-orphan"
    )
    names = relationship(
        "DeviceName", back_populates="device", cascade="all, delete-orphan"
    )
    udis = relationship(
        "DeviceUdi", back_populates="device", cascade="all, delete-orphan"
    )
