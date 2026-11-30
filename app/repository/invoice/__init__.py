from app.core.logging import trace_methods
from app.repository.base import BaseRepository

from .core import _CoreMixin
from .full import _FullMixin

__all__ = ["InvoiceRepository"]


@trace_methods
class InvoiceRepository(_CoreMixin, _FullMixin, BaseRepository):
    """All Invoice DB I/O: reads and search (core.py), writes (full.py)."""
