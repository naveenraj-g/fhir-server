"""The search-index child tables of List. Derived from ListModel.content - never read to build a
response. No ForeignKey on a `reference_id` (the public id of another resource) and no
UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("list_resource.id"), nullable=False, index=True
    )


class ListIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "list_resource_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    list_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    list_row = relationship("ListModel", back_populates="identifiers")


class ListToken(Base):
    """`code` and `empty-reason`, told apart by `param`: one row per coding, plus a code-less
    row for a concept with only `text`."""

    __tablename__ = "list_resource_token"
    __table_args__ = (Index("ix_list_resource_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    list_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    list_row = relationship("ListModel", back_populates="tokens")


class ListItem(Base):
    """`item`: one row per `entry.item` that has a `reference` or an `identifier`. A versioned
    `Type/<id>/_history/<v>` is indexed under the resource."""

    __tablename__ = "list_resource_item"
    __table_args__ = (
        Index("ix_list_resource_item_type_id", "reference_type", "reference_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    list_pk = _parent()
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    list_row = relationship("ListModel", back_populates="items")


class ListNote(Base):
    """`notes`: one row per `note.text`, as written and normalized."""

    __tablename__ = "list_resource_note"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    list_pk = _parent()
    text = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    list_row = relationship("ListModel", back_populates="notes")
