"""`_revinclude=Provenance:target` - the one reverse include **every** resource supports, because
asking for a resource together with its Provenance is how Provenance is read (`target` is
Reference(Any)). Rather than declaring it on each registry, `SearchRegistry.all_revincludes`
adds it from here. The Provenance registry is imported lazily."""

from __future__ import annotations

from functools import cache

from app.fhir.search.params import IncludeTarget


@cache
def target_provenance_revinclude(resource_type: str) -> IncludeTarget:
    """Provenance:target for rows of `resource_type`: the Provenances (same tenant) that name one
    of them in `target`."""

    async def fetch(session, ctx, rows):
        from app.fhir.search.execute import kind_of
        from app.repository.provenance.search import (
            revinclude_provenances_via_reference,
        )

        return await revinclude_provenances_via_reference(
            "target", resource_type, kind_of(resource_type).public_id
        )(session, ctx, rows)

    return IncludeTarget("Provenance", "target", resource_type, fetch, reverse=True)
