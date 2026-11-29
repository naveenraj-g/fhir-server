from sqlalchemy import BigInteger, Column, Enum, Sequence
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import SubstanceStatus

substance_id_seq = Sequence(
    "substance_pub_seq", start=640000, increment=1, metadata=Base.metadata
)

# R4 target of Substance.ingredient.substanceReference.
SUBSTANCE_REFERENCE_TYPES = ("Substance",)


class SubstanceModel(TenantAuditMixin, Base):
    """FHIR R4 Substance - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.substance). Every other column and child table
    exists only because a FHIR R4 Substance search parameter filters on it
    (https://www.hl7.org/fhir/R4/substance.html#search) and is derived from `content` on every
    write by app.repository.substance._indexer.

    Search parameter -> storage:
      status               -> status (the Postgres enum `substance_status`, required binding)
      identifier           -> SubstanceIdentifier (0..*)
      container-identifier -> SubstanceContainerIdentifier (`instance.identifier` of every
                              instance)
      category, code       -> SubstanceToken (one shared table; `code` reads Substance.code and
                              every `ingredient.substanceCodeableConcept`)
      expiry, quantity     -> SubstanceInstance (one row per `instance` that has an expiry or a
                              quantity value)
      substance-reference  -> SubstanceReference (one row per
                              `ingredient.substanceReference`)
      _id                  -> substance_id;  _lastUpdated -> updated_at/created_at

    `description`, `ingredient.quantity` and `extension` live only in `content`.

    No `user_id`: a Substance is a shared tenant-level entity. No DB-level CHECK or UNIQUE
    constraints."""

    __tablename__ = "substance"

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    substance_id = Column(
        BigInteger,
        substance_id_seq,
        server_default=substance_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            SubstanceStatus,
            name="substance_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )

    identifiers = relationship(
        "SubstanceIdentifier", back_populates="substance", cascade="all, delete-orphan"
    )
    container_identifiers = relationship(
        "SubstanceContainerIdentifier",
        back_populates="substance",
        cascade="all, delete-orphan",
    )
    tokens = relationship(
        "SubstanceToken", back_populates="substance", cascade="all, delete-orphan"
    )
    instances = relationship(
        "SubstanceInstance", back_populates="substance", cascade="all, delete-orphan"
    )
    references = relationship(
        "SubstanceReference", back_populates="substance", cascade="all, delete-orphan"
    )
