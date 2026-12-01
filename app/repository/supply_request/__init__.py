from app.core.logging import trace_methods
from app.repository.base import BaseRepository

from .core import _CoreMixin
from .full import _FullMixin

__all__ = ["SupplyRequestRepository"]


@trace_methods
class SupplyRequestRepository(_CoreMixin, _FullMixin, BaseRepository):
    """All SupplyRequest DB I/O: reads and search (core.py), writes (full.py)."""
