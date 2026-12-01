from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import NutritionOrderStatus

nutrition_order_id_seq = Sequence(
    "nutrition_order_pub_seq", start=790000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters held on the row ...
PATIENT_TYPES = ("Patient",)
ENCOUNTER_TYPES = ("Encounter",)
ORDERER_TYPES = ("Practitioner", "PractitionerRole")
# ... and of the repeating one, held in NutritionOrderReference rows.
REFERENCE_TYPES = {
    "instantiates-canonical": ("PlanDefinition", "ActivityDefinition"),
}


class NutritionOrderModel(TenantAuditMixin, Base):
    """FHIR R4 NutritionOrder - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.nutrition_order). Every other column and child
    table exists only because a FHIR R4 NutritionOrder search parameter filters on it
    (https://www.hl7.org/fhir/R4/nutritionorder.html#search) and is derived from `content` on
    every write by app.repository.nutrition_order._indexer.

    Search parameter -> storage:
      status           -> status (enum `nutrition_order_status`)
      datetime         -> date_start/_end (the half-open range `dateTime` covers)
      patient          -> patient_reference/_type/_id + patient_identifier_*
      encounter        -> encounter_*;  provider -> orderer_*
      identifier       -> NutritionOrderIdentifier
      additive, formula, oraldiet, supplement -> NutritionOrderToken (told apart by `param`)
      instantiates-canonical -> NutritionOrderReference
      instantiates-uri -> NutritionOrderInstantiatesUri
      _id              -> nutrition_order_id;  _lastUpdated -> updated_at/created_at

    Everything without a parameter (`instantiates`, `intent`, `allergyIntolerance`, the food
    preferences, the schedules, nutrients, textures, quantities and instructions, `note`) lives
    only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "nutrition_order"
    __table_args__ = (
        Index("ix_nutrition_order_date", "date_start", "date_end"),
        Index("ix_nutrition_order_patient_type_id", "patient_type", "patient_id"),
        Index("ix_nutrition_order_encounter_type_id", "encounter_type", "encounter_id"),
        Index("ix_nutrition_order_orderer_type_id", "orderer_type", "orderer_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    nutrition_order_id = Column(
        BigInteger,
        nutrition_order_id_seq,
        server_default=nutrition_order_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            NutritionOrderStatus,
            name="nutrition_order_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    date_start = Column(DateTime(timezone=True), nullable=True)
    date_end = Column(DateTime(timezone=True), nullable=True)

    # patient (1..1)
    patient_reference = Column(String, nullable=True)
    patient_type = Column(String, nullable=True)
    patient_id = Column(BigInteger, nullable=True)
    patient_identifier_system = Column(String, nullable=True)
    patient_identifier_value = Column(String, nullable=True)

    # encounter (0..1)
    encounter_reference = Column(String, nullable=True)
    encounter_type = Column(String, nullable=True)
    encounter_id = Column(BigInteger, nullable=True)
    encounter_identifier_system = Column(String, nullable=True)
    encounter_identifier_value = Column(String, nullable=True)

    # orderer (0..1)
    orderer_reference = Column(String, nullable=True)
    orderer_type = Column(String, nullable=True)
    orderer_id = Column(BigInteger, nullable=True)
    orderer_identifier_system = Column(String, nullable=True)
    orderer_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "NutritionOrderIdentifier",
        back_populates="nutrition_order",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "NutritionOrderToken",
        back_populates="nutrition_order",
        cascade="all, delete-orphan",
    )
    references = relationship(
        "NutritionOrderReference",
        back_populates="nutrition_order",
        cascade="all, delete-orphan",
    )
    instantiates_uris = relationship(
        "NutritionOrderInstantiatesUri",
        back_populates="nutrition_order",
        cascade="all, delete-orphan",
    )
