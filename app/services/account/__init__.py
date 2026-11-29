from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["AccountService"]


@trace_methods
class AccountService(_CoreMixin):
    """All Account business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
