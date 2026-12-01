from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


class PersonLink(Base):
    """Search index for `link`, `patient`, `practitioner` and `relatedperson`: one row per
    Person.link.target that has a `reference` or an `identifier`. A versioned
    `Type/<id>/_history/<v>` is indexed under the resource. No ForeignKey on `reference_id`
    (the public id of another resource). Derived from PersonModel.content - never read to build
    a response."""

    __tablename__ = "person_link"
    __table_args__ = (
        Index("ix_person_link_type_id", "reference_type", "reference_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    person_pk = Column(BigInteger, ForeignKey("person.id"), nullable=False, index=True)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    person = relationship("PersonModel", back_populates="links")
