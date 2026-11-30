"""The search-index child tables of PaymentNotice. Derived from the row's `content` - never read
to build a response. No UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


def _parent() -> Column:
    return Column(
        BigInteger, ForeignKey("payment_notice.id"), nullable=False, index=True
    )


class PaymentNoticeIdentifier(Base):
    """`identifier`: one row per identifier x `type.coding` (one type-less row when it has no
    coded type), so `:of-type` matches type and value on the same row."""

    __tablename__ = "payment_notice_identifier"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    payment_notice_pk = _parent()
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    type_system = Column(String, nullable=True)
    type_code = Column(String, nullable=True)
    type_text_norm = Column(String, nullable=True)
    type_display_norm = Column(String, nullable=True)

    payment_notice = relationship("PaymentNoticeModel", back_populates="identifiers")


class PaymentNoticePaymentStatus(Base):
    """`payment-status`: one row per coding of `paymentStatus`, plus a code-less row for a
    concept with only `text`."""

    __tablename__ = "payment_notice_payment_status"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    payment_notice_pk = _parent()
    system = Column(String, nullable=True)
    code = Column(String, nullable=True, index=True)
    display_norm = Column(String, nullable=True)
    text_norm = Column(String, nullable=True)

    payment_notice = relationship(
        "PaymentNoticeModel", back_populates="payment_statuses"
    )
