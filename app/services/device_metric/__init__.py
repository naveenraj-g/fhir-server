from app.core.logging import trace_methods

from .core import _CoreMixin

__all__ = ["DeviceMetricService"]


@trace_methods
class DeviceMetricService(_CoreMixin):
    """All DeviceMetric business logic. __init__ (repository=...) is
    inherited from _CoreMixin."""
