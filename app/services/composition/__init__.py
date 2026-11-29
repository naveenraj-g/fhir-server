from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["CompositionService"]


@trace_methods
class CompositionService(_CoreMixin):
    """All Composition business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
