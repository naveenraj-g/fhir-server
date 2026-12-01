from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["AdverseEventService"]


@trace_methods
class AdverseEventService(_CoreMixin):
    """All AdverseEvent business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
