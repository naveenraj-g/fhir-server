from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


class ProvenanceToken(Base):
    """Search index for the three token parameters, told apart by `param`: `agent-role` (every
    coding of every `agent.role`), `agent-type` (`agent.type`) and `signature-type` (every
    Coding in `signature.type`). A concept with only `text` gets a code-less row, so `:text`
    still finds it. Derived from ProvenanceModel.content - never read to build a response."""

    __tablename__ = "provenance_token"
    __table_args__ = (Index("ix_provenance_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    provenance_pk = Column(
        BigInteger, ForeignKey("provenance.id"), nullable=False, index=True
    )
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    provenance = relationship("ProvenanceModel", back_populates="tokens")
