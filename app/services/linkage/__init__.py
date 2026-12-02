from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["LinkageService"]


@trace_methods
class LinkageService(_CoreMixin):
    """All Linkage business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
