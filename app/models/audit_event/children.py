"""The search-index child tables of AuditEvent. Derived from AuditEventModel.content - never read
to build a response. No ForeignKey on a `reference_id` (the public id of another resource) and
no UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base

from .core import AGENT_TYPES, ENTITY_TYPES, SOURCE_TYPES

# Which search parameter an AuditEventReference row feeds, the element it is read from, and the
# resource types that element can point at.
REFERENCE_PARAMS = {
    "agent": "agent.who",
    "source": "source.observer",
    "entity": "entity.what",
}
REFERENCE_TYPES = {
    "agent": AGENT_TYPES,
    "source": SOURCE_TYPES,
    "entity": ENTITY_TYPES,
}


def _parent() -> Column:
    return Column(BigInteger, ForeignKey("audit_event.id"), nullable=False, index=True)


class AuditEventToken(Base):
    """`type`, `subtype`, `agent-role`, `altid`, `site`, `entity-type` and `entity-role`, told
    apart by `param`: one row per coding, plus a code-less row for a text-only concept."""

    __tablename__ = "audit_event_token"
    __table_args__ = (Index("ix_audit_event_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    audit_event_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    audit_event = relationship("AuditEventModel", back_populates="tokens")


class AuditEventString(Base):
    """`agent-name`, `address` (agent.network.address) and `entity-name`, told apart by `param`:
    each value as written and normalized."""

    __tablename__ = "audit_event_string"
    __table_args__ = (
        Index(
            "ix_audit_event_string_param_norm",
            "param",
            "value_norm",
            postgresql_ops={"value_norm": "text_pattern_ops"},
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    audit_event_pk = _parent()
    param = Column(String, nullable=False)
    value = Column(String, nullable=True)
    value_norm = Column(String, nullable=True)

    audit_event = relationship("AuditEventModel", back_populates="strings")


class AuditEventReference(Base):
    """`agent`, `source` and `entity`, told apart by `param`: one row per Reference that has a
    `reference` or an `identifier`. A versioned `Type/<id>/_history/<v>` is indexed under the
    resource."""

    __tablename__ = "audit_event_reference"
    __table_args__ = (
        Index(
            "ix_audit_event_reference_param_type_id",
            "param",
            "reference_type",
            "reference_id",
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    audit_event_pk = _parent()
    param = Column(String, nullable=False)
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    audit_event = relationship("AuditEventModel", back_populates="references")


class AuditEventPolicy(Base):
    """`policy`: one row per `agent.policy` uri."""

    __tablename__ = "audit_event_policy"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    audit_event_pk = _parent()
    uri = Column(String, nullable=True, index=True)

    audit_event = relationship("AuditEventModel", back_populates="policies")
