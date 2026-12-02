from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["ContractService"]


@trace_methods
class ContractService(_CoreMixin):
    """All Contract business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
