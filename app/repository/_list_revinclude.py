"""`_revinclude=List:...` declarations for the registries of the resources a List points at
(`subject` / `patient`: Patient, Group, Device, Location; `encounter`: Encounter; `source`: the
people and devices; `item`: List itself).

Kept in one neutral module that imports the List registry lazily, so the registries do not import
each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def column_list_revincludes(
    params: tuple[str, ...], prefix: str, resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """List:<param> - lists whose `prefix` column reference (`subject`, `encounter`, `source`)
    points at one of the matched rows of `resource_type`."""

    async def fetch(session, ctx, rows):
        from app.repository.list_resource.search import revinclude_lists_via_column

        return await revinclude_lists_via_column(prefix, resource_type, key)(
            session, ctx, rows
        )

    return tuple(
        IncludeTarget("List", param, resource_type, fetch, reverse=True)
        for param in params
    )


def item_list_revincludes(resource_type: str, key) -> tuple[IncludeTarget, ...]:
    """List:item - lists with an entry pointing at one of the matched rows."""

    async def fetch(session, ctx, rows):
        from app.repository.list_resource.search import revinclude_lists_via_item

        return await revinclude_lists_via_item(resource_type, key)(session, ctx, rows)

    return (IncludeTarget("List", "item", resource_type, fetch, reverse=True),)
