from app.core.logging import trace_methods
from app.repository.base import BaseRepository

from .core import _CoreMixin
from .full import _FullMixin

__all__ = ["DeviceUseStatementRepository"]


@trace_methods
class DeviceUseStatementRepository(_CoreMixin, _FullMixin, BaseRepository):
    """All DeviceUseStatement DB I/O: reads and search (core.py), writes (full.py)."""
