from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin
from app.schemas.enums import AdministrativeGender

person_id_seq = Sequence(
    "person_pub_seq", start=860000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters.
LINK_TYPES = ("Patient", "Practitioner", "Person", "RelatedPerson")
ORGANIZATION_TYPES = ("Organization",)


class PersonModel(TenantAuditMixin, Base):
    """FHIR R4 Person - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.person). Every other column and child table
    exists only because a FHIR R4 Person search parameter filters on it
    (https://www.hl7.org/fhir/R4/person.html#search) and is derived from `content` on every
    write by app.repository.person._indexer.

    Search parameter -> storage:
      gender       -> gender (0..1, column)
      birthdate    -> birth_date_start/_end (the half-open range the date covers)
      organization -> organization_reference/_type/_id + organization_identifier_*
                      (Person.managingOrganization)
      name, phonetic          -> PersonName (one row per HumanName)
      identifier              -> PersonIdentifier
      telecom, phone, email   -> PersonTelecom
      address, address-*      -> PersonAddress
      link, patient, practitioner, relatedperson
                              -> PersonLink (one row per link.target)
      _id          -> person_id;  _lastUpdated -> updated_at/created_at

    `active`, `photo` and `link.assurance` have no search parameter and live only in `content`.

    No `user_id`: it is not a FHIR element, and only Patient and Practitioner carry one. No
    DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "person"
    __table_args__ = (
        Index("ix_person_birth_date", "birth_date_start", "birth_date_end"),
        Index("ix_person_organization_type_id", "organization_type", "organization_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    person_id = Column(
        BigInteger,
        person_id_seq,
        server_default=person_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    gender = Column(
        Enum(AdministrativeGender, name="administrative_gender", create_type=False),
        nullable=True,
    )
    birth_date_start = Column(DateTime(timezone=True), nullable=True)
    birth_date_end = Column(DateTime(timezone=True), nullable=True)

    # managingOrganization (0..1)
    organization_reference = Column(String, nullable=True)
    organization_type = Column(String, nullable=True)
    organization_id = Column(BigInteger, nullable=True)
    organization_identifier_system = Column(String, nullable=True)
    organization_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "PersonIdentifier",
        back_populates="person",
        cascade="all, delete-orphan",
    )
    names = relationship(
        "PersonName",
        back_populates="person",
        cascade="all, delete-orphan",
    )
    telecoms = relationship(
        "PersonTelecom",
        back_populates="person",
        cascade="all, delete-orphan",
    )
    addresses = relationship(
        "PersonAddress",
        back_populates="person",
        cascade="all, delete-orphan",
    )
    links = relationship(
        "PersonLink",
        back_populates="person",
        cascade="all, delete-orphan",
    )
