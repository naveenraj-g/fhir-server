"""`_revinclude=Linkage:author` declarations for the registries of the resources a Linkage's
`author` points at (Practitioner, PractitionerRole, Organization).

Kept in one neutral module that imports the Linkage registry lazily, so the registries do not
import each other at load (same arrangement as `_contract_revinclude`). `item` and `source` are
Reference(Any): there is no reverse include for them."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def reference_linkage_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """Linkage:author - linkages whose `author` points at one of the matched rows of
    `resource_type`."""

    async def fetch(session, ctx, rows):
        from app.repository.linkage.search import revinclude_linkages_via_author

        return await revinclude_linkages_via_author(resource_type, key)(
            session, ctx, rows
        )

    return tuple(
        IncludeTarget("Linkage", param, resource_type, fetch, reverse=True)
        for param in params
    )
