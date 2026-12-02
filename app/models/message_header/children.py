"""The search-index child tables of MessageHeader. Derived from MessageHeaderModel.content -
never read to build a response. No ForeignKey on a `reference_id` / `*_id` (the public id of
another resource) and no UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("message_header.id"), nullable=False, index=True
    )


class MessageHeaderDestination(Base):
    """`destination` (0..*): one row per destination, holding what `destination` (the name),
    `destination-uri` (the endpoint), `receiver` and `target` read, so the parts of one
    destination stay together."""

    __tablename__ = "message_header_destination"
    __table_args__ = (
        Index("ix_message_header_destination_receiver", "receiver_type", "receiver_id"),
        Index("ix_message_header_destination_target", "target_type", "target_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    message_header_pk = _parent()
    name = Column(String, nullable=True)
    name_norm = Column(String, nullable=True)
    endpoint = Column(String, nullable=True, index=True)

    receiver_reference = Column(String, nullable=True)
    receiver_type = Column(String, nullable=True)
    receiver_id = Column(BigInteger, nullable=True)
    receiver_identifier_system = Column(String, nullable=True)
    receiver_identifier_value = Column(String, nullable=True)

    target_reference = Column(String, nullable=True)
    target_type = Column(String, nullable=True)
    target_id = Column(BigInteger, nullable=True)
    target_identifier_system = Column(String, nullable=True)
    target_identifier_value = Column(String, nullable=True)

    message_header = relationship("MessageHeaderModel", back_populates="destinations")


class MessageHeaderFocus(Base):
    """`focus` (0..*, **Reference(Any)**): one row per Reference that has a `reference` or an
    `identifier`. `reference_type` is a plain string (any relative `Type/<id>` names a type); a
    versioned `Type/<id>/_history/<v>` is indexed under the resource."""

    __tablename__ = "message_header_focus"
    __table_args__ = (
        Index("ix_message_header_focus_type_id", "reference_type", "reference_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    message_header_pk = _parent()
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    message_header = relationship("MessageHeaderModel", back_populates="focuses")
