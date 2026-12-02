from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["MessageHeaderService"]


@trace_methods
class MessageHeaderService(_CoreMixin):
    """All MessageHeader business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
