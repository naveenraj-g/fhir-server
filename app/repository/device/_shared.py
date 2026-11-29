from sqlalchemy.orm import selectinload

from app.models.device import DeviceModel

# Relationship attributes the search index owns - every one is rebuilt on each write.
INDEX_RELATIONSHIPS = ("identifiers", "types", "names", "udis")


def _with_relationships(stmt):
    """Eager-load the search-index child rows. Only needed when a write is about to replace them
    (patch_full) - reads never touch them, since every response is served straight from
    DeviceModel.content."""
    return stmt.options(
        *(selectinload(getattr(DeviceModel, rel)) for rel in INDEX_RELATIONSHIPS)
    )
