from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["CoverageService"]


@trace_methods
class CoverageService(_CoreMixin):
    """All Coverage business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
