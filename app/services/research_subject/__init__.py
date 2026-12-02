from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["ResearchSubjectService"]


@trace_methods
class ResearchSubjectService(_CoreMixin):
    """All ResearchSubject business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
