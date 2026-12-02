import re

from sqlalchemy.orm import selectinload

from app.models.library import LibraryModel

# Relationship attributes the search index owns - every one is rebuilt on each write.
INDEX_RELATIONSHIPS = ("identifiers", "tokens", "context_quantities", "references")


def _with_relationships(stmt):
    """Eager-load the search-index child rows. Only needed when a write is about to replace them
    (patch_full) - reads never touch them, since every response is served straight from the
    row's `content`."""
    return stmt.options(
        *(selectinload(getattr(LibraryModel, rel)) for rel in INDEX_RELATIONSHIPS)
    )


_REF = re.compile(r"^(?P<type>[A-Za-z]+)/(?P<id>\d+)$")


def any_typed(reference: str | None) -> tuple[str, int] | None:
    """('Library', 7) for a relative `Type/<id>` canonical: any type names a resource."""
    match = _REF.match(reference or "")
    return (match["type"], int(match["id"])) if match else None
