"""The search-index child tables of DeviceRequest. Derived from DeviceRequestModel.content - never read
to build a response. No ForeignKey on a `reference_id` (the public id of another resource) and
no UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("device_request.id"), nullable=False, index=True
    )


class DeviceRequestIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "device_request_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    device_request_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    device_request = relationship("DeviceRequestModel", back_populates="identifiers")


class DeviceRequestToken(Base):
    """`code` (`codeCodeableConcept`), under `param`: one row per coding, plus a code-less row
    for a concept with only `text`."""

    __tablename__ = "device_request_token"
    __table_args__ = (Index("ix_device_request_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    device_request_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    device_request = relationship("DeviceRequestModel", back_populates="tokens")


class DeviceRequestReference(Base):
    """`based-on`, `prior-request`, `insurance` and `instantiates-canonical`, told apart by
    `param`: one row per Reference that has a `reference` or an `identifier` (a canonical URL
    is held as the `reference`). A versioned `Type/<id>/_history/<v>` is indexed under the
    resource."""

    __tablename__ = "device_request_reference"
    __table_args__ = (
        Index(
            "ix_device_request_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    device_request_pk = _parent()
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    device_request = relationship("DeviceRequestModel", back_populates="references")


class DeviceRequestInstantiatesUri(Base):
    """`instantiates-uri`: one row per URI."""

    __tablename__ = "device_request_instantiates_uri"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    device_request_pk = _parent()
    uri = Column(String, nullable=False, index=True)

    device_request = relationship(
        "DeviceRequestModel", back_populates="instantiates_uris"
    )
