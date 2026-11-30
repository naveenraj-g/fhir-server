from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["InsurancePlanService"]


@trace_methods
class InsurancePlanService(_CoreMixin):
    """All InsurancePlan business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
