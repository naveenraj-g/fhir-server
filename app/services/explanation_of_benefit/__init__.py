from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["ExplanationOfBenefitService"]


@trace_methods
class ExplanationOfBenefitService(_CoreMixin):
    """All ExplanationOfBenefit business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
