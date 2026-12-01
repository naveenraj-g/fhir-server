from sqlalchemy import BigInteger, Column, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import SupplyDeliveryStatus

supply_delivery_id_seq = Sequence(
    "supply_delivery_pub_seq", start=820000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters held on the row (`patient` the element allows
# only a Patient, though the search parameter also lists Group) ...
PATIENT_TYPES = ("Patient",)
SUPPLIER_TYPES = ("Practitioner", "Organization", "PractitionerRole")
# ... and of the repeating one, held in SupplyDeliveryReference rows.
REFERENCE_TYPES = {"receiver": ("Practitioner", "PractitionerRole")}
# search parameter -> element it reads
REFERENCE_PARAMS = {"receiver": "receiver"}


class SupplyDeliveryModel(TenantAuditMixin, Base):
    """FHIR R4 SupplyDelivery - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.supply_delivery). Every other column and child
    table exists only because a FHIR R4 SupplyDelivery search parameter filters on it
    (https://www.hl7.org/fhir/R4/supplydelivery.html#search) and is derived from `content` on
    every write by app.repository.supply_delivery._indexer.

    Search parameter -> storage:
      status           -> status (enum `supply_delivery_status`)
      patient          -> patient_reference/_type/_id + patient_identifier_*
      supplier         -> supplier_*
      identifier       -> SupplyDeliveryIdentifier
      receiver         -> SupplyDeliveryReference
      _id              -> supply_delivery_id;  _lastUpdated -> updated_at/created_at

    Everything without a parameter (`basedOn`, `partOf`, `type`, `suppliedItem`,
    `occurrence[x]`, `destination`) lives only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "supply_delivery"
    __table_args__ = (
        Index("ix_supply_delivery_patient_type_id", "patient_type", "patient_id"),
        Index("ix_supply_delivery_supplier_type_id", "supplier_type", "supplier_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    supply_delivery_id = Column(
        BigInteger,
        supply_delivery_id_seq,
        server_default=supply_delivery_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            SupplyDeliveryStatus,
            name="supply_delivery_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )

    # patient (0..1)
    patient_reference = Column(String, nullable=True)
    patient_type = Column(String, nullable=True)
    patient_id = Column(BigInteger, nullable=True)
    patient_identifier_system = Column(String, nullable=True)
    patient_identifier_value = Column(String, nullable=True)

    # supplier (0..1)
    supplier_reference = Column(String, nullable=True)
    supplier_type = Column(String, nullable=True)
    supplier_id = Column(BigInteger, nullable=True)
    supplier_identifier_system = Column(String, nullable=True)
    supplier_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "SupplyDeliveryIdentifier",
        back_populates="supply_delivery",
        cascade="all, delete-orphan",
    )
    references = relationship(
        "SupplyDeliveryReference",
        back_populates="supply_delivery",
        cascade="all, delete-orphan",
    )
