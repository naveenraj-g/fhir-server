from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["ClaimResponseService"]


@trace_methods
class ClaimResponseService(_CoreMixin):
    """All ClaimResponse business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
