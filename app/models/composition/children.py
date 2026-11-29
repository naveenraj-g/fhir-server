"""The search-index child tables of Composition. Derived from CompositionModel.content - never
read to build a response. No ForeignKey on a `reference_id` (the public id of another resource)
and no UniqueConstraint."""

from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base

from .core import ATTESTER_TYPES, AUTHOR_TYPES, ENTRY_TYPES

# Which search parameter a CompositionReference row feeds, the element it is read from, and the
# resource types that element can point at.
REFERENCE_PARAMS = {
    "attester": "attester.party",
    "author": "author",
    "entry": "section.entry",
}
REFERENCE_TYPES = {
    "attester": ATTESTER_TYPES,
    "author": AUTHOR_TYPES,
    "entry": ENTRY_TYPES,
}


def _parent() -> Column:
    return Column(BigInteger, ForeignKey("composition.id"), nullable=False, index=True)


class CompositionIdentifier(Base):
    """`identifier`: one row per `type.coding` of the identifier (one type-less row when it has
    no coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "composition_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    composition_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    composition = relationship("CompositionModel", back_populates="identifiers")


class CompositionToken(Base):
    """`type`, `category`, `context` (event.code) and `section` (section.code), told apart by
    `param`: one row per coding, plus a code-less row for a concept with only `text`."""

    __tablename__ = "composition_token"
    __table_args__ = (Index("ix_composition_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    composition_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    composition = relationship("CompositionModel", back_populates="tokens")


class CompositionReference(Base):
    """`attester`, `author` and `entry`, told apart by `param`: one row per Reference that has a
    `reference` or an `identifier`. A versioned `Type/<id>/_history/<v>` is indexed under the
    resource."""

    __tablename__ = "composition_reference"
    __table_args__ = (
        Index(
            "ix_composition_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    composition_pk = _parent()
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    composition = relationship("CompositionModel", back_populates="references")


class CompositionEvent(Base):
    """`period`: one row per `event.period`, the half-open range it covers (NULL = open)."""

    __tablename__ = "composition_event"
    __table_args__ = (
        Index("ix_composition_event_period", "period_start", "period_end"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    composition_pk = _parent()
    period_start = Column(DateTime(timezone=True), nullable=True)
    period_end = Column(DateTime(timezone=True), nullable=True)

    composition = relationship("CompositionModel", back_populates="events")


class CompositionRelatesTo(Base):
    """One row per `relatesTo`: `related-id` reads `identifier_*` (a targetIdentifier),
    `related-ref` reads `reference_*` (a targetReference)."""

    __tablename__ = "composition_relates_to"
    __table_args__ = (
        Index("ix_composition_relates_to_type_id", "reference_type", "reference_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    composition_pk = _parent()
    identifier_system = Column(String, nullable=True)
    identifier_value = Column(String, nullable=True, index=True)
    identifier_type_system = Column(String, nullable=True)
    identifier_type_code = Column(String, nullable=True)
    identifier_type_text_norm = Column(String, nullable=True)
    identifier_type_display_norm = Column(String, nullable=True)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    composition = relationship("CompositionModel", back_populates="relations")
