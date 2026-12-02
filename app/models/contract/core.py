from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin
from app.models.shared.resource_types import ANY_RESOURCE_TYPES

from .enums import ContractStatus

contract_id_seq = Sequence(
    "contract_pub_seq", start=940000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters. `subject` is Reference(Any) (the shared tuple:
# `is_any()` checks identity).
SUBJECT_TYPES = ANY_RESOURCE_TYPES
AUTHORITY_TYPES = ("Organization",)
DOMAIN_TYPES = ("Location",)
SIGNER_TYPES = (
    "Practitioner",
    "Organization",
    "Patient",
    "PractitionerRole",
    "RelatedPerson",
)


class ContractModel(TenantAuditMixin, Base):
    """FHIR R4 Contract - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.contract). Every other column and child table
    exists only because a FHIR R4 Contract search parameter filters on it
    (https://www.hl7.org/fhir/R4/contract.html#search) and is derived from `content` on every
    write by app.repository.contract._indexer.

    Search parameter -> storage:
      status           -> status (enum `contract_status`)
      issued           -> issued_start/_end (the half-open range the dateTime covers)
      url              -> url (a uri)
      instantiates     -> instantiates_uri (`instantiatesUri`, a uri)
      identifier       -> ContractIdentifier
      subject, patient,
      authority, domain,
      signer           -> ContractReference (one shared table: `subject` is Reference(Any) and
                          `patient` reads its rows that name a Patient; `signer` reads
                          signer.party)
      _id              -> contract_id;  _lastUpdated -> updated_at/created_at

    Everything else - the whole `term` tree, `contentDefinition`, `legalState`, `topic[x]`,
    `legallyBinding[x]`, `friendly` / `legal` / `rule`, each signer's signature and so on - lives
    only in `content`.

    No `user_id`: a Contract is a shared tenant-level entity. No DB-level CHECK or UNIQUE
    constraints."""

    __tablename__ = "contract"
    __table_args__ = (Index("ix_contract_issued", "issued_start", "issued_end"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    contract_id = Column(
        BigInteger,
        contract_id_seq,
        server_default=contract_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            ContractStatus,
            name="contract_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    issued_start = Column(DateTime(timezone=True), nullable=True)
    issued_end = Column(DateTime(timezone=True), nullable=True)
    url = Column(String, nullable=True, index=True)
    instantiates_uri = Column(String, nullable=True, index=True)

    identifiers = relationship(
        "ContractIdentifier",
        back_populates="contract",
        cascade="all, delete-orphan",
    )
    references = relationship(
        "ContractReference",
        back_populates="contract",
        cascade="all, delete-orphan",
    )
