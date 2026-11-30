from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["ImagingStudyService"]


@trace_methods
class ImagingStudyService(_CoreMixin):
    """All ImagingStudy business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
