from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["ProvenanceService"]


@trace_methods
class ProvenanceService(_CoreMixin):
    """All Provenance business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
