from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


class SubstanceToken(Base):
    """Search index for the two CodeableConcept token parameters, told apart by `param`:
    `category`, and `code` (Substance.code and every `ingredient.substanceCodeableConcept`).
    One row per coding of each concept, plus a code-less row for a concept with only `text`, so
    `:text` still finds it. Derived from SubstanceModel.content - never read to build a
    response."""

    __tablename__ = "substance_token"
    __table_args__ = (Index("ix_substance_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    substance_pk = Column(
        BigInteger, ForeignKey("substance.id"), nullable=False, index=True
    )
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    substance = relationship("SubstanceModel", back_populates="tokens")
