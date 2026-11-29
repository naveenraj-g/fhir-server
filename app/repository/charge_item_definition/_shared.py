from sqlalchemy.orm import selectinload

from app.models.charge_item_definition import ChargeItemDefinitionModel

# Relationship attributes the search index owns - every one is rebuilt on each write.
INDEX_RELATIONSHIPS = ("identifiers", "tokens", "context_quantities")


def _with_relationships(stmt):
    """Eager-load the search-index child rows. Only needed when a write is about to replace them
    (patch_full) - reads never touch them, since every response is served straight from the
    row's `content`."""
    return stmt.options(
        *(
            selectinload(getattr(ChargeItemDefinitionModel, rel))
            for rel in INDEX_RELATIONSHIPS
        )
    )
