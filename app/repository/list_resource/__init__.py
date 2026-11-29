from app.core.logging import trace_methods
from app.repository.base import BaseRepository

from .core import _CoreMixin
from .full import _FullMixin

__all__ = ["ListRepository"]


@trace_methods
class ListRepository(_CoreMixin, _FullMixin, BaseRepository):
    """All List DB I/O: reads and search (core.py), writes (full.py)."""
