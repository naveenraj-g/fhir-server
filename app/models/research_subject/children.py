"""The search-index child table of ResearchSubject. Derived from ResearchSubjectModel.content -
never read to build a response. No UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


class ResearchSubjectIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "research_subject_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    research_subject_pk = Column(
        BigInteger, ForeignKey("research_subject.id"), nullable=False, index=True
    )
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    research_subject = relationship(
        "ResearchSubjectModel", back_populates="identifiers"
    )
