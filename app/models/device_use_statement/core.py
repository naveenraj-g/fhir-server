from sqlalchemy import BigInteger, Column, Index, Sequence, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base
from app.models.shared import TenantAuditMixin

device_use_statement_id_seq = Sequence(
    "device_use_statement_pub_seq", start=770000, increment=1, metadata=Base.metadata
)

# R4 targets of the reference search parameters.
SUBJECT_TYPES = ("Patient", "Group")
DEVICE_TYPES = ("Device",)


class DeviceUseStatementModel(TenantAuditMixin, Base):
    """FHIR R4 DeviceUseStatement - content-based storage, like every other resource.

    `content` (JSONB) holds the whole resource exactly as validated on write; it is the single
    source of truth, and GET serves it back as-is (`id`/`meta` are stamped on at read time from
    this row's own columns - see app.fhir.mappers.device_use_statement). Every other column and
    the child table exist only because a FHIR R4 DeviceUseStatement search parameter filters on
    it (https://www.hl7.org/fhir/R4/deviceusestatement.html#search) and are derived from
    `content` on every write by app.repository.device_use_statement._indexer.

    Search parameter -> storage:
      subject, patient -> subject_reference/_type/_id + subject_identifier_*
                          (`patient` is `subject` narrowed to Patients)
      device           -> device_*
      identifier       -> DeviceUseStatementIdentifier
      _id              -> device_use_statement_id;  _lastUpdated -> updated_at/created_at

    R4 defines no `status` search parameter, so `status` has no column or enum. It and
    everything else (`basedOn`, `derivedFrom`, `timing[x]`, `recordedOn`, `source`,
    `reasonCode`, `reasonReference`, `bodySite`, `note`) live only in `content`.

    No `user_id`. No DB-level CHECK or UNIQUE constraints."""

    __tablename__ = "device_use_statement"
    __table_args__ = (
        Index("ix_device_use_statement_subject_type_id", "subject_type", "subject_id"),
        Index("ix_device_use_statement_device_type_id", "device_type", "device_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True, index=True)
    device_use_statement_id = Column(
        BigInteger,
        device_use_statement_id_seq,
        server_default=device_use_statement_id_seq.next_value(),
        unique=True,
        index=True,
        nullable=False,
    )

    # The whole FHIR resource minus resourceType/id/meta (server-stamped).
    content = Column(JSONB, nullable=False)

    # -- Search index (derived from `content`) --
    # subject (1..1)
    subject_reference = Column(String, nullable=True)
    subject_type = Column(String, nullable=True)
    subject_id = Column(BigInteger, nullable=True)
    subject_identifier_system = Column(String, nullable=True)
    subject_identifier_value = Column(String, nullable=True)

    # device (1..1)
    device_reference = Column(String, nullable=True)
    device_type = Column(String, nullable=True)
    device_id = Column(BigInteger, nullable=True)
    device_identifier_system = Column(String, nullable=True)
    device_identifier_value = Column(String, nullable=True)

    identifiers = relationship(
        "DeviceUseStatementIdentifier",
        back_populates="device_use_statement",
        cascade="all, delete-orphan",
    )
