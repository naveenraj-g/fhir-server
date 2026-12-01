"""The search-index child tables of BodyStructure. Derived from BodyStructureModel.content - never read
to build a response. No UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("body_structure.id"), nullable=False, index=True
    )


class BodyStructureIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "body_structure_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    body_structure_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    body_structure = relationship("BodyStructureModel", back_populates="identifiers")


class BodyStructureToken(Base):
    """`location` and `morphology`, told apart by `param`: one row per coding, plus a code-less row for a concept with only
    `text`."""

    __tablename__ = "body_structure_token"
    __table_args__ = (Index("ix_body_structure_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    body_structure_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    body_structure = relationship("BodyStructureModel", back_populates="tokens")
