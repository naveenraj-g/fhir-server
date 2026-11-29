from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["CoverageEligibilityRequestService"]


@trace_methods
class CoverageEligibilityRequestService(_CoreMixin):
    """All CoverageEligibilityRequest business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
