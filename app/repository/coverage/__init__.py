from app.core.logging import trace_methods
from app.repository.base import BaseRepository

from .core import _CoreMixin
from .full import _FullMixin

__all__ = ["CoverageRepository"]


@trace_methods
class CoverageRepository(_CoreMixin, _FullMixin, BaseRepository):
    """All Coverage DB I/O: reads and search (core.py), writes (full.py)."""
