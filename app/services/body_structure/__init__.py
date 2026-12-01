from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["BodyStructureService"]


@trace_methods
class BodyStructureService(_CoreMixin):
    """All BodyStructure business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
