"""The search-index child tables of AdverseEvent. Derived from AdverseEventModel.content - never read
to build a response. No ForeignKey on a `reference_id` (the public id of another resource) and
no UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("adverse_event.id"), nullable=False, index=True
    )


class AdverseEventToken(Base):
    """`category`, `event`, `seriousness` and `severity`, told apart by `param`: one row per
    coding, plus a code-less row for a concept with only `text`."""

    __tablename__ = "adverse_event_token"
    __table_args__ = (Index("ix_adverse_event_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    adverse_event_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    adverse_event = relationship("AdverseEventModel", back_populates="tokens")


class AdverseEventReference(Base):
    """`resultingcondition`, `study` and `substance` (`suspectEntity.instance`), told apart
    by `param`: one row per Reference that has a `reference` or an `identifier`. A versioned
    `Type/<id>/_history/<v>` is indexed under the resource."""

    __tablename__ = "adverse_event_reference"
    __table_args__ = (
        Index(
            "ix_adverse_event_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    adverse_event_pk = _parent()
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    adverse_event = relationship("AdverseEventModel", back_populates="references")
