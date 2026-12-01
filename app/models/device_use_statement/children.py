"""The search-index child tables of DeviceUseStatement. Derived from DeviceUseStatementModel.content - never read
to build a response. No UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("device_use_statement.id"), nullable=False, index=True
    )


class DeviceUseStatementIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "device_use_statement_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    device_use_statement_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    device_use_statement = relationship(
        "DeviceUseStatementModel", back_populates="identifiers"
    )
