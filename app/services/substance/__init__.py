from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["SubstanceService"]


@trace_methods
class SubstanceService(_CoreMixin):
    """All Substance business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
