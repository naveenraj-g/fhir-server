"""The search-index child tables of Invoice. Derived from InvoiceModel.content - never read to
build a response. No ForeignKey on a `reference_id` (the public id of another resource) and no
UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(BigInteger, ForeignKey("invoice.id"), nullable=False, index=True)


class InvoiceIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "invoice_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    invoice_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    invoice = relationship("InvoiceModel", back_populates="identifiers")


class InvoiceToken(Base):
    """`type` and `participant-role`, told apart by `param`: one row per coding, plus a
    code-less row for a concept with only `text`."""

    __tablename__ = "invoice_token"
    __table_args__ = (Index("ix_invoice_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    invoice_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    invoice = relationship("InvoiceModel", back_populates="tokens")


class InvoiceParticipant(Base):
    """`participant`: one row per `participant.actor` that has a `reference` or an `identifier`.
    A versioned `Type/<id>/_history/<v>` is indexed under the resource."""

    __tablename__ = "invoice_participant"
    __table_args__ = (
        Index("ix_invoice_participant_type_id", "reference_type", "reference_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    invoice_pk = _parent()
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    invoice = relationship("InvoiceModel", back_populates="participants")
