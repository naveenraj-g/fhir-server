from sqlalchemy import BigInteger, Column, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

device_definition_id_seq = Sequence(
    "device_definition_pub_seq", start=970000, increment=1, metadata=Base.metadata
)

# R4 target of the `parent` reference search parameter (DeviceDefinition.parentDevice).
PARENT_TYPES = ("DeviceDefinition",)


class DeviceDefinitionModel(TenantAuditMixin, Base):
    """FHIR R4 DeviceDefinition - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.device_definition). Every other column and child
    table exists only because a FHIR R4 DeviceDefinition search parameter filters on it
    (https://www.hl7.org/fhir/R4/devicedefinition.html#search) and is derived from `content` on
    every write by app.repository.device_definition._indexer.

    A DeviceDefinition is the *kind* of device (a catalogue entry: manufacturer, model, UDI,
    capabilities, properties); a Device is one physical instance of it (`Device.definition`).

    Search parameter -> storage:
      parent     -> parent_reference/_type/_id + parent_identifier_* (parentDevice, 0..1)
      identifier -> DeviceDefinitionIdentifier
      type       -> DeviceDefinitionType (one row per coding, plus a code-less row for text only)
      _id        -> device_definition_id;  _lastUpdated -> updated_at/created_at

    Everything without a parameter (`udiDeviceIdentifier`, `manufacturer[x]`, `deviceName`,
    `modelNumber`, `specialization`, `version`, `safety`, `shelfLifeStorage`,
    `physicalCharacteristics`, `languageCode`, `capability`, `property`, `owner`, `contact`,
    `url`, `onlineInformation`, `note`, `quantity`, `material`) lives only in `content`.
    `deviceName.type` has a required binding but no search parameter reads it, so it is not an
    enum column.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "device_definition"
    __table_args__ = (
        Index("ix_device_definition_parent_type_id", "parent_type", "parent_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    device_definition_id = Column(
        BigInteger,
        device_definition_id_seq,
        server_default=device_definition_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    # parent (0..1): the DeviceDefinition this one is part of
    parent_reference = Column(String, nullable=True)
    parent_type = Column(String, nullable=True)
    parent_id = Column(BigInteger, nullable=True)
    parent_identifier_system = Column(String, nullable=True)
    parent_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "DeviceDefinitionIdentifier",
        back_populates="device_definition",
        cascade="all, delete-orphan",
    )
    types = relationship(
        "DeviceDefinitionType",
        back_populates="device_definition",
        cascade="all, delete-orphan",
    )
