"""The search-index child tables of Account. Derived from AccountModel.content - never read to
build a response. No ForeignKey on a `reference_id` (the public id of another resource) and no
UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, Index, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(BigInteger, ForeignKey("account.id"), nullable=False, index=True)


class AccountIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "account_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    account_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    account = relationship("AccountModel", back_populates="identifiers")


class AccountToken(Base):
    """`type`: one row per coding, plus a code-less row for a concept with only `text`."""

    __tablename__ = "account_token"
    __table_args__ = (Index("ix_account_token_param_code", "param", "code"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    account_pk = _parent()
    param = Column(String, nullable=False)
    system = Column(String, nullable=True)
    code = Column(String, nullable=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    account = relationship("AccountModel", back_populates="tokens")


class AccountSubject(Base):
    """`subject` / `patient`: one row per subject that has a `reference` or an `identifier`. A
    versioned `Type/<id>/_history/<v>` is indexed under the resource."""

    __tablename__ = "account_subject"
    __table_args__ = (
        Index("ix_account_subject_type_id", "reference_type", "reference_id"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    account_pk = _parent()
    reference_reference = Column(String, nullable=True)
    reference_type = Column(String, nullable=True)
    reference_id = Column(BigInteger, nullable=True)
    reference_identifier_system = Column(String, nullable=True)
    reference_identifier_value = Column(String, nullable=True)

    account = relationship("AccountModel", back_populates="subjects")
