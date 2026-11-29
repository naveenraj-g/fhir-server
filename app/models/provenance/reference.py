from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base

from .core import AGENT_TYPES, ENTITY_TYPES, TARGET_TYPES

# Which search parameter a ProvenanceReference row feeds, the element it is read from, and the
# resource types that element can point at.
REFERENCE_PARAMS = {
    "target": "target",
    "agent": "agent.who",
    "entity": "entity.what",
}
REFERENCE_TYPES = {
    "target": TARGET_TYPES,
    "agent": AGENT_TYPES,
    "entity": ENTITY_TYPES,
}


class ProvenanceReference(Base):
    """Search index for the reference parameters `target` (and its narrowed view `patient`),
    `agent` and `entity`: one row per Reference that has a `reference` or an `identifier`.
    `reference_type` / `reference_id` are filled for a relative `Type/<id>`, including a
    versioned one (`Type/<id>/_history/<v>`, common in Provenance), so a search for the resource
    finds it; an absolute URL stays in `reference_reference`. No ForeignKey on `reference_id`.
    Derived from ProvenanceModel.content - never read to build a response."""

    __tablename__ = "provenance_reference"
    __table_args__ = (
        Index(
            "ix_provenance_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    provenance_pk = Column(
        BigInteger, ForeignKey("provenance.id"), nullable=False, index=True
    )
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    provenance = relationship("ProvenanceModel", back_populates="references")
