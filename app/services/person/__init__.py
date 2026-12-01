from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["PersonService"]


@trace_methods
class PersonService(_CoreMixin):
    """All Person business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
