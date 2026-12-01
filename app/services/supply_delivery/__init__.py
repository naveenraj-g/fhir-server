from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["SupplyDeliveryService"]


@trace_methods
class SupplyDeliveryService(_CoreMixin):
    """All SupplyDelivery business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
