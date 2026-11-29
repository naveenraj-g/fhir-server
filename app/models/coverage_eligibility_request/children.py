"""The search-index child table of CoverageEligibilityRequest. Derived from the row's `content` -
never read to build a response. No UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


class CoverageEligibilityRequestIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row.

    The parent column is `request_pk`: the full resource name would push index names past
    Postgres's 63-character limit."""

    __tablename__ = "coverage_eligibility_request_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    request_pk = Column(
        BigInteger,
        ForeignKey("coverage_eligibility_request.id"),
        nullable=False,
        index=True,
    )
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    request = relationship(
        "CoverageEligibilityRequestModel", back_populates="identifiers"
    )
