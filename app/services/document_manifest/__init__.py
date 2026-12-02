from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["DocumentManifestService"]


@trace_methods
class DocumentManifestService(_CoreMixin):
    """All DocumentManifest business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
