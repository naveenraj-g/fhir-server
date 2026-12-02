from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["BasicService"]


@trace_methods
class BasicService(_CoreMixin):
    """All Basic business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
