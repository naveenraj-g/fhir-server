"""The search-index child tables of Media. Derived from MediaModel.content - never read
to build a response. No ForeignKey on a `reference_id` (the public id of another resource) and
no UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(BigInteger, ForeignKey("media.id"), nullable=False, index=True)


class MediaIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "media_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    media_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    media = relationship("MediaModel", back_populates="identifiers")


class MediaToken(Base):
    """`type`, `modality`, `view` and `site`, told apart by `param`: one row per coding, plus a
    code-less row for a concept with only `text`."""

    __tablename__ = "media_token"
    __table_args__ = (Index("ix_media_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    media_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    media = relationship("MediaModel", back_populates="tokens")


class MediaReference(Base):
    """`based-on`: one row per Reference that has a `reference` or an `identifier`. A versioned
    `Type/<id>/_history/<v>` is indexed under the resource."""

    __tablename__ = "media_reference"
    __table_args__ = (
        Index(
            "ix_media_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    media_pk = _parent()
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    media = relationship("MediaModel", back_populates="references")
