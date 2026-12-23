from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import ChargeItemDefinitionStatus

# ChargeItemDefinition.instance, a Reference in FHIR R5 (https://hl7.org/fhir/R5/chargeitemdefinition.html):
# what the definition is the charge template for. R4 allowed only the first three.
INSTANCE_TYPES = (
    "Medication",
    "Substance",
    "Device",
    "DeviceDefinition",
    "ActivityDefinition",
    "PlanDefinition",
    "HealthcareService",
)

charge_item_definition_id_seq = Sequence(
    "charge_item_definition_pub_seq", start=710000, increment=1, metadata=Base.metadata
)


class ChargeItemDefinitionModel(TenantAuditMixin, Base):
    """FHIR **R5** ChargeItemDefinition (the one resource this server serves in R5, see
    app.fhir.versions) - stored whole in `content`, with the canonical-resource search index
    ActivityDefinition uses (without `name`, `topic` and relatedArtifact, which R5 gives this
    resource no search parameter for).

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.charge_item_definition). Every other column and
    child table exists only because a FHIR R5 ChargeItemDefinition search parameter filters on it
    (https://hl7.org/fhir/R5/chargeitemdefinition.html#search), plus `instance`, and is derived
    from `content` on every write by app.repository.charge_item_definition._indexer.

    Search parameter -> storage:
      url                   -> url (uri; exact, `:below` / `:above`)
      version               -> version (a string read as a token: the code only, exact)
      title, description,
      publisher             -> title/title_norm, description/description_norm,
                               publisher/publisher_norm (as written and normalized)
      status                -> status (enum `charge_item_definition_status`)
      date                  -> date_start/_end (the half-open range the dateTime covers)
      effective             -> ChargeItemDefinitionApplicability (one row per
                               `applicability.effectivePeriod`; R5 has no top-level period)
      instance              -> ChargeItemDefinitionInstance (a server-defined parameter: R5 has no
                               search parameter for `instance`, which is why this version exists)
      identifier            -> ChargeItemDefinitionIdentifier
      jurisdiction,
      context-type, context -> ChargeItemDefinitionToken (told apart by `param`;
                               `context-type` / `context` carry the useContext's slot)
      context-quantity      -> ChargeItemDefinitionContextQuantity (a Quantity or a Range)
      context-type-value,
      context-type-quantity -> composites over the useContext rows (same slot)
      _id                   -> charge_item_definition_id;  _lastUpdated -> updated_at/created_at

    R5 defines no search parameter for `name`, `code`, `derivedFromUri`, `partOf`, `replaces`,
    `versionAlgorithm[x]`, `copyrightLabel`, the rest of `applicability` or `propertyGroup`; they
    live only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "charge_item_definition"
    __table_args__ = (
        Index("ix_charge_item_definition_date", "date_start", "date_end"),
        Index("ix_charge_item_definition_title_norm", "title_norm"),
        Index("ix_charge_item_definition_url", "url"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    charge_item_definition_id = Column(
        BigInteger,
        charge_item_definition_id_seq,
        server_default=charge_item_definition_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            ChargeItemDefinitionStatus,
            name="charge_item_definition_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    url = Column(String, nullable=True)
    version = Column(String, nullable=True)
    title = Column(String, nullable=True)
    title_norm = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    description_norm = Column(Text, nullable=True)
    publisher = Column(String, nullable=True)
    publisher_norm = Column(String, nullable=True)

    # date (0..1 dateTime): the half-open [start, end) range it covers.
    date_start = Column(DateTime(timezone=True), nullable=True)
    date_end = Column(DateTime(timezone=True), nullable=True)

    identifiers = relationship(
        "ChargeItemDefinitionIdentifier",
        back_populates="definition",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "ChargeItemDefinitionToken",
        back_populates="definition",
        cascade="all, delete-orphan",
    )
    context_quantities = relationship(
        "ChargeItemDefinitionContextQuantity",
        back_populates="definition",
        cascade="all, delete-orphan",
    )
    applicabilities = relationship(
        "ChargeItemDefinitionApplicability",
        back_populates="definition",
        cascade="all, delete-orphan",
    )
    instances = relationship(
        "ChargeItemDefinitionInstance",
        back_populates="definition",
        cascade="all, delete-orphan",
    )
