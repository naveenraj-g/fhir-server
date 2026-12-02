"""The search-index child tables of DocumentManifest. Derived from
DocumentManifestModel.content - never read to build a response. No ForeignKey on a
`reference_id` (the public id of another resource) and no UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base

from .core import AUTHOR_TYPES, ITEM_TYPES, RECIPIENT_TYPES, RELATED_REF_TYPES

# Which search parameter a DocumentManifestReference row feeds, the element it is read from, and
# the resource types that element can point at.
REFERENCE_PARAMS = {
    "author": "author",
    "recipient": "recipient",
    "item": "content",
    "related-ref": "related.ref",
}
REFERENCE_TYPES = {
    "author": AUTHOR_TYPES,
    "recipient": RECIPIENT_TYPES,
    "item": ITEM_TYPES,
    "related-ref": RELATED_REF_TYPES,
}


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("document_manifest.id"), nullable=False, index=True
    )


class DocumentManifestIdentifier(Base):
    """`identifier` (masterIdentifier and every identifier) and `related-id` (every
    `related.identifier`), told apart by `param`: one row per `type.coding` of the identifier (one
    type-less row when it has no coded type), so `:of-type` matches type and value on the same
    row."""

    __tablename__ = "document_manifest_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    document_manifest_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    document_manifest = relationship(
        "DocumentManifestModel", back_populates="identifiers"
    )


class DocumentManifestToken(Base):
    """`type` (the only CodeableConcept parameter), told apart by `param`: one row per coding,
    plus a code-less row for a concept with only `text`."""

    __tablename__ = "document_manifest_token"
    __table_args__ = (Index("ix_document_manifest_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    document_manifest_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    document_manifest = relationship("DocumentManifestModel", back_populates="tokens")


class DocumentManifestReference(Base):
    """`author`, `recipient`, `item` (content) and `related-ref` (related.ref), told apart by
    `param`: one row per Reference that has a `reference` or an `identifier`. A versioned
    `Type/<id>/_history/<v>` is indexed under the resource."""

    __tablename__ = "document_manifest_reference"
    __table_args__ = (
        Index(
            "ix_document_manifest_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    document_manifest_pk = _parent()
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    document_manifest = relationship(
        "DocumentManifestModel", back_populates="references"
    )
