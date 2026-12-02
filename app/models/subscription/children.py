"""The search-index child table of Subscription. Derived from SubscriptionModel.content - never
read to build a response. No UniqueConstraint."""

from sqlalchemy import BigInteger, Column, ForeignKey, String
from sqlalchemy.orm import relationship

from app.core.database import FHIRBase as Base


class SubscriptionContact(Base):
    """`contact`: one row per ContactPoint that has a value. R4 searches a ContactPoint as a
    token: the code is matched against `value`, the optional system part of `system|code`
    against `use`."""

    __tablename__ = "subscription_contact"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    subscription_pk = Column(
        BigInteger, ForeignKey("subscription.id"), nullable=False, index=True
    )
    system = Column(String, nullable=True)
    value = Column(String, nullable=True, index=True)
    use = Column(String, nullable=True)

    subscription = relationship("SubscriptionModel", back_populates="contacts")
