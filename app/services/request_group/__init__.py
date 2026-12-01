from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["RequestGroupService"]


@trace_methods
class RequestGroupService(_CoreMixin):
    """All RequestGroup business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
