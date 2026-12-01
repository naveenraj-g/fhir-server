from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["SupplyRequestService"]


@trace_methods
class SupplyRequestService(_CoreMixin):
    """All SupplyRequest business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
