from sqlalchemy import BigInteger, Column, DateTime, Enum, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

from .enums import AccountStatus

account_id_seq = Sequence(
    "account_pub_seq", start=690000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters.
SUBJECT_TYPES = (
    "Patient",
    "Device",
    "Practitioner",
    "PractitionerRole",
    "Location",
    "HealthcareService",
    "Organization",
)
OWNER_TYPES = ("Organization",)


class AccountModel(TenantAuditMixin, Base):
    """FHIR R4 Account - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.account). Every other column and child table
    exists only because a FHIR R4 Account search parameter filters on it
    (https://www.hl7.org/fhir/R4/account.html#search) and is derived from `content` on every
    write by app.repository.account._indexer.

    Search parameter -> storage:
      status          -> status (enum `account_status`)
      name            -> name / name_norm
      period          -> service_period_start/_end (servicePeriod, the half-open range it covers)
      owner           -> owner_reference/_type/_id + owner_identifier_*
      subject, patient -> AccountSubject (one row per subject; `patient` reads the rows that name
                          a Patient)
      identifier      -> AccountIdentifier
      type            -> AccountToken
      _id             -> account_id;  _lastUpdated -> updated_at/created_at

    `coverage`, `description`, `guarantor` and `partOf` have no search parameter and live only
    in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "account"
    __table_args__ = (
        Index(
            "ix_account_service_period", "service_period_start", "service_period_end"
        ),
        Index("ix_account_owner_type_id", "owner_type", "owner_id"),
        Index(
            "ix_account_name_norm",
            "name_norm",
            postgresql_ops={"name_norm": "text_pattern_ops"},
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    account_id = Column(
        BigInteger,
        account_id_seq,
        server_default=account_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    status = Column(
        Enum(
            AccountStatus,
            name="account_status",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=True,
        index=True,
    )
    name = Column(String, nullable=True)
    name_norm = Column(String, nullable=True)
    service_period_start = Column(DateTime(timezone=True), nullable=True)
    service_period_end = Column(DateTime(timezone=True), nullable=True)

    # owner (0..1)
    owner_reference = Column(String, nullable=True)
    owner_type = Column(String, nullable=True)
    owner_id = Column(BigInteger, nullable=True)
    owner_identifier_system = Column(String, nullable=True)
    owner_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "AccountIdentifier", back_populates="account", cascade="all, delete-orphan"
    )
    tokens = relationship(
        "AccountToken", back_populates="account", cascade="all, delete-orphan"
    )
    subjects = relationship(
        "AccountSubject", back_populates="account", cascade="all, delete-orphan"
    )
