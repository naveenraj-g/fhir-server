from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["ResearchStudyService"]


@trace_methods
class ResearchStudyService(_CoreMixin):
    """All ResearchStudy business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
