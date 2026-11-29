from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["ClaimService"]


@trace_methods
class ClaimService(_CoreMixin):
    """All Claim business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
