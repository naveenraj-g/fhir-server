from sqlalchemy import BigInteger, Column, DateTime, Index, Numeric, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

charge_item_id_seq = Sequence(
    "charge_item_pub_seq", start=700000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters.
SUBJECT_TYPES = ("Group", "Patient")
CONTEXT_TYPES = ("EpisodeOfCare", "Encounter")
ENTERER_TYPES = (
    "Practitioner",
    "Organization",
    "Device",
    "Patient",
    "PractitionerRole",
    "RelatedPerson",
)
ACTOR_TYPES = (
    "Practitioner",
    "Organization",
    "CareTeam",
    "Device",
    "Patient",
    "PractitionerRole",
    "RelatedPerson",
)
ORGANIZATION_TYPES = ("Organization",)
ACCOUNT_TYPES = ("Account",)
SERVICE_TYPES = (
    "Immunization",
    "MedicationDispense",
    "SupplyDelivery",
    "Observation",
    "DiagnosticReport",
    "ImagingStudy",
    "MedicationAdministration",
    "Procedure",
)

# The code system `price-override` matches a Money's currency under (R4 search.html#quantity).
CURRENCY_SYSTEM = "urn:iso:std:iso:4217"


class ChargeItemModel(TenantAuditMixin, Base):
    """FHIR R4 ChargeItem - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.charge_item). Every other column and child
    table exists only because a FHIR R4 ChargeItem search parameter filters on it
    (https://www.hl7.org/fhir/R4/chargeitem.html#search) and is derived from `content` on every
    write by app.repository.charge_item._indexer.

    Search parameter -> storage:
      occurrence              -> occurrence_start/_end (occurrence[x], the half-open range)
      entered-date            -> entered_start/_end
      factor-override         -> factor_override
      quantity                -> quantity_value/_system/_code/_unit
      price-override          -> price_value/_system/_code (the Money's amount and currency)
      subject, patient        -> subject_reference/_type/_id + subject_identifier_*
                                 (`patient` is `subject` narrowed to Patients)
      context                 -> context_*;  enterer -> enterer_*
      performing-organization -> performing_organization_*
      requesting-organization -> requesting_organization_*
      identifier              -> ChargeItemIdentifier
      code, performer-function -> ChargeItemToken (one shared table, told apart by `param`)
      account, performer-actor,
      service                 -> ChargeItemReference (one shared table, by `param`)
      _id                     -> charge_item_id;  _lastUpdated -> updated_at/created_at

    **R4 defines no `status` search parameter for ChargeItem**, so `status` has no column. It and
    everything else without a parameter (`definitionUri`, `partOf`, `costCenter`, `bodysite`,
    `overrideReason`, `reason`, `product[x]`, `note`, `supportingInformation`) live only in
    `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "charge_item"
    __table_args__ = (
        Index("ix_charge_item_occurrence", "occurrence_start", "occurrence_end"),
        Index("ix_charge_item_entered", "entered_start", "entered_end"),
        Index("ix_charge_item_subject_type_id", "subject_type", "subject_id"),
        Index("ix_charge_item_context_type_id", "context_type", "context_id"),
        Index("ix_charge_item_enterer_type_id", "enterer_type", "enterer_id"),
        Index(
            "ix_charge_item_performing_organization_type_id",
            "performing_organization_type",
            "performing_organization_id",
        ),
        Index(
            "ix_charge_item_requesting_organization_type_id",
            "requesting_organization_type",
            "requesting_organization_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    charge_item_id = Column(
        BigInteger,
        charge_item_id_seq,
        server_default=charge_item_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    occurrence_start = Column(DateTime(timezone=True), nullable=True)
    occurrence_end = Column(DateTime(timezone=True), nullable=True)
    entered_start = Column(DateTime(timezone=True), nullable=True)
    entered_end = Column(DateTime(timezone=True), nullable=True)
    factor_override = Column(Numeric, nullable=True)
    quantity_value = Column(Numeric, nullable=True)
    quantity_system = Column(String, nullable=True)
    quantity_code = Column(String, nullable=True)
    quantity_unit = Column(String, nullable=True)
    price_value = Column(Numeric, nullable=True)
    price_system = Column(String, nullable=True)
    price_code = Column(String, nullable=True)

    # subject (1..1)
    subject_reference = Column(String, nullable=True)
    subject_type = Column(String, nullable=True)
    subject_id = Column(BigInteger, nullable=True)
    subject_identifier_system = Column(String, nullable=True)
    subject_identifier_value = Column(String, nullable=True)

    # context (0..1)
    context_reference = Column(String, nullable=True)
    context_type = Column(String, nullable=True)
    context_id = Column(BigInteger, nullable=True)
    context_identifier_system = Column(String, nullable=True)
    context_identifier_value = Column(String, nullable=True)

    # enterer (0..1)
    enterer_reference = Column(String, nullable=True)
    enterer_type = Column(String, nullable=True)
    enterer_id = Column(BigInteger, nullable=True)
    enterer_identifier_system = Column(String, nullable=True)
    enterer_identifier_value = Column(String, nullable=True)

    # performingOrganization (0..1)
    performing_organization_reference = Column(String, nullable=True)
    performing_organization_type = Column(String, nullable=True)
    performing_organization_id = Column(BigInteger, nullable=True)
    performing_organization_identifier_system = Column(String, nullable=True)
    performing_organization_identifier_value = Column(String, nullable=True)

    # requestingOrganization (0..1)
    requesting_organization_reference = Column(String, nullable=True)
    requesting_organization_type = Column(String, nullable=True)
    requesting_organization_id = Column(BigInteger, nullable=True)
    requesting_organization_identifier_system = Column(String, nullable=True)
    requesting_organization_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "ChargeItemIdentifier",
        back_populates="charge_item",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "ChargeItemToken", back_populates="charge_item", cascade="all, delete-orphan"
    )
    references = relationship(
        "ChargeItemReference",
        back_populates="charge_item",
        cascade="all, delete-orphan",
    )
