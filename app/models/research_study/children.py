"""The search-index child tables of ResearchStudy. Derived from ResearchStudyModel.content -
never read to build a response. The parent column is `study_pk` to keep index names short. No
ForeignKey on a `reference_id` (the public id of another resource) and no UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base

# search parameter -> (element it reads, the type a relative reference must name)
REFERENCE_PARAMS = {
    "partof": ("partOf", "ResearchStudy"),
    "protocol": ("protocol", "PlanDefinition"),
    "site": ("site", "Location"),
}
# search parameter -> the CodeableConcept element it reads (every one is 0..*)
TOKEN_PARAMS = {
    "category": "category",
    "focus": "focus",
    "keyword": "keyword",
    "location": "location",
}


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("research_study.id"), nullable=False, index=True
    )


class ResearchStudyIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "research_study_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    study_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    research_study = relationship("ResearchStudyModel", back_populates="identifiers")


class ResearchStudyToken(Base):
    """`category`, `focus`, `keyword` and `location`, under `param` (see TOKEN_PARAMS): one row
    per coding, plus a code-less row for a concept with only `text`."""

    __tablename__ = "research_study_token"
    __table_args__ = (Index("ix_research_study_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    study_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    research_study = relationship("ResearchStudyModel", back_populates="tokens")


class ResearchStudyReference(Base):
    """`partof`, `protocol` and `site`, under `param` (see REFERENCE_PARAMS): one row per
    Reference that has a `reference` or an `identifier`. `reference_type` is a plain string; a
    versioned `Type/<id>/_history/<v>` is indexed under the resource."""

    __tablename__ = "research_study_reference"
    __table_args__ = (
        Index(
            "ix_research_study_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    study_pk = _parent()
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    research_study = relationship("ResearchStudyModel", back_populates="references")
