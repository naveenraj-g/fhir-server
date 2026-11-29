"""The search-index child tables of Coverage. Derived from CoverageModel.content - never read to
build a response. No ForeignKey on a `reference_id` (the public id of another resource) and no
UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(BigInteger, ForeignKey("coverage.id"), nullable=False, index=True)


class CoverageIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "coverage_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    coverage_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    coverage = relationship("CoverageModel", back_populates="identifiers")


class CoverageToken(Base):
    """`type` and `class-type` (class.type), told apart by `param`: one row per coding, plus a
    code-less row for a concept with only `text`."""

    __tablename__ = "coverage_token"
    __table_args__ = (Index("ix_coverage_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    coverage_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    coverage = relationship("CoverageModel", back_populates="tokens")


class CoveragePayor(Base):
    """`payor`: one row per payor that has a `reference` or an `identifier`. A versioned
    `Type/<id>/_history/<v>` is indexed under the resource."""

    __tablename__ = "coverage_payor"
    __table_args__ = (
        Index("ix_coverage_payor_type_id", "reference_type", "reference_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    coverage_pk = _parent()
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    coverage = relationship("CoverageModel", back_populates="payors")


class CoverageClassValue(Base):
    """`class-value`: one row per `class.value`, as written and normalized."""

    __tablename__ = "coverage_class_value"
    __table_args__ = (
        Index(
            "ix_coverage_class_value_norm",
            "value_norm",
            postgresql_ops={"value_norm": "text_pattern_ops"},
        ),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    coverage_pk = _parent()
    value = Column(String, nullable=True)
    value_norm = Column(String, nullable=True)

    coverage = relationship("CoverageModel", back_populates="class_values")
