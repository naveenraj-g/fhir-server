"""The search-index child tables of Library. Derived from the row's `content` -
never read to build a response. No UniqueConstraint.

The parent column is `definition_pk`: the full resource name would make index names close to
Postgres's 63-character limit."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base

# Search parameters held in LibraryToken, and the Library element each reads.
TOKEN_PARAMS = {
    "jurisdiction": "jurisdiction",
    "topic": "topic",
    "type": "type",
    "content-type": "content.contentType",
    "context-type": "useContext.code",
    "context": "useContext.value as CodeableConcept",
}

# Search parameters held in LibraryReference: the five relatedArtifact types, whose `resource`
# is a canonical URL.
REFERENCE_PARAMS = {
    "composed-of": "relatedArtifact.where(type='composed-of').resource",
    "depends-on": "relatedArtifact.where(type='depends-on').resource",
    "derived-from": "relatedArtifact.where(type='derived-from').resource",
    "predecessor": "relatedArtifact.where(type='predecessor').resource",
    "successor": "relatedArtifact.where(type='successor').resource",
}


def _parent() -> Column:
    return Column(
        BigInteger,
        ForeignKey("library.id"),
        nullable=False,
        index=True,
    )


class LibraryIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "library_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    definition_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    definition = relationship("LibraryModel", back_populates="identifiers")


class LibraryToken(Base):
    """`jurisdiction`, `topic`, `type`, `content-type`, `context-type` and `context`, told apart
    by `param` (see TOKEN_PARAMS). `content-type` is a plain string (`content.contentType`): one
    row per attachment, holding the code with no system. `slot` is the useContext a
    `context-type` / `context` row came from (0 otherwise), which is what lets the composites
    pair a code with the value of the same useContext."""

    __tablename__ = "library_token"
    __table_args__ = (Index("ix_library_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    definition_pk = _parent()
    param = Column(String, nullable=False)
    slot = Column(Integer, nullable=False, default=0)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    definition = relationship("LibraryModel", back_populates="tokens")


class LibraryContextQuantity(Base):
    """`context-quantity`: one row per useContext whose value is a Quantity (low == high) or a
    Range (an open end is NULL)."""

    __tablename__ = "library_context_quantity"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    definition_pk = _parent()
    slot = Column(Integer, nullable=False, default=0)
    quantity_low = Column(Numeric, nullable=True)
    quantity_high = Column(Numeric, nullable=True)
    quantity_system = Column(String, nullable=True)
    quantity_code = Column(String, nullable=True)
    quantity_unit = Column(String, nullable=True)

    definition = relationship("LibraryModel", back_populates="context_quantities")


class LibraryReference(Base):
    """Search index for the five `relatedArtifact` reference parameters (`composed-of`,
    `depends-on`, `derived-from`, `predecessor`, `successor`): one row per canonical URL. `param`
    says which search parameter the row belongs to (see REFERENCE_PARAMS). Derived from the
    row's `content` - never read to build a response.

    R4's `RelatedArtifact.resource` is a canonical URL (a string, not a Reference object): the
    row keeps the raw string in `reference_reference` (a versioned `url|1.0` is also found by the
    unversioned `url`), and a relative `Type/<id>` is additionally resolved into `reference_type`
    / `reference_id` (a plain string, not a Postgres enum) so a search by `Type/<id>`, chaining
    and `_include` work for it.

    No ForeignKey on `reference_id` (the public id of another resource) and no UniqueConstraint:
    R4 does not forbid listing the same artifact twice."""

    __tablename__ = "library_reference"
    __table_args__ = (
        Index(
            "ix_library_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    definition_pk = _parent()
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)

    definition = relationship("LibraryModel", back_populates="references")
