"""The search-index child table of Linkage. Derived from LinkageModel.content - never read to
build a response. No ForeignKey on a `reference_id` (the public id of another resource) and no
UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


class LinkageItem(Base):
    """`item` (1..*): one row per item that has a `reference` or an `identifier`, holding its
    `type` and its `resource` (**Reference(Any)**) together, so `source` (the items whose type
    is `source`) and `item` (all of them) read the same rows. `reference_type` is a plain string
    (any relative `Type/<id>` names a type); a versioned `Type/<id>/_history/<v>` is indexed
    under the resource."""

    __tablename__ = "linkage_item"
    __table_args__ = (
        Index(
            "ix_linkage_item_type_ref",
            "item_type",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    linkage_pk = Column(
        BigInteger, ForeignKey("linkage.id"), nullable=False, index=True
    )
    # `source` | `alternate` | `historical`: a plain string (no search parameter reads it as a
    # token, so it is not an enum column)
    item_type = Column(String, nullable=True)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    linkage = relationship("LinkageModel", back_populates="items")
