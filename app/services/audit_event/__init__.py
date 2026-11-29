from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["AuditEventService"]


@trace_methods
class AuditEventService(_CoreMixin):
    """All AuditEvent business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
