"""The search-index child tables of Basic. Derived from BasicModel.content - never read to build
a response. No ForeignKey on a `reference_id` (the public id of another resource) and no
UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(BigInteger, ForeignKey("basic.id"), nullable=False, index=True)


class BasicIdentifier(Base):
    """`identifier`: one row per `type.coding` of each identifier (one type-less row when it has
    no coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "basic_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    basic_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    basic = relationship("BasicModel", back_populates="identifiers")


class BasicCode(Base):
    """`code`: one row per coding of the CodeableConcept, plus a code-less row for a concept with
    only `text`. The binding is `example`, so the code is a plain string, not an enum."""

    __tablename__ = "basic_code"
    __table_args__ = (Index("ix_basic_code_system_code", "system", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    basic_pk = _parent()
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    basic = relationship("BasicModel", back_populates="codes")
