from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["DeviceUseStatementService"]


@trace_methods
class DeviceUseStatementService(_CoreMixin):
    """All DeviceUseStatement business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
