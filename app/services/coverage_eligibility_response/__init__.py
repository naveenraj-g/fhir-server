from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["CoverageEligibilityResponseService"]


@trace_methods
class CoverageEligibilityResponseService(_CoreMixin):
    """All CoverageEligibilityResponse business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
