from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["InvoiceService"]


@trace_methods
class InvoiceService(_CoreMixin):
    """All Invoice business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
