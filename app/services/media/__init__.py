from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["MediaService"]


@trace_methods
class MediaService(_CoreMixin):
    """All Media business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
