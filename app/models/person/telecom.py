from sqlalchemy import BigInteger, Column, ForeignKey, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


class PersonTelecom(Base):
    """Search index for `telecom`, `phone` and `email` (0..*): one row per
    Person.telecom that has a value. Derived from
    PersonModel.content — never read to build a response.

    R4 searches a ContactPoint as a token: the code is matched against
    `value`, the optional system part of `system|code` against `use`.
    `phone` / `email` additionally require `system` to be that kind.
    No row for a ContactPoint with no value."""

    __tablename__ = "person_telecom"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    person_pk = Column(BigInteger, ForeignKey("person.id"), nullable=False, index=True)
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    use = Column(String, nullable=True)

    person = relationship("PersonModel", back_populates="telecoms")
