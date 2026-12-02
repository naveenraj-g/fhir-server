"""`_revinclude=Basic:...` declarations for the registries of the resources a Basic points at
(`author`: Practitioner, PractitionerRole, Organization, Patient, RelatedPerson; `subject` /
`patient`: Patient).

Kept in one neutral module that imports the Basic registry lazily, so the registries do not
import each other at load (same arrangement as `_composition_revinclude`). `subject` is
Reference(Any): only Patient declares the reverse include for it."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def column_basic_revincludes(
    params: tuple[str, ...], prefix: str, resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """Basic:<param> - basics whose `prefix` column reference (`subject`, `author`) points at
    one of the matched rows of `resource_type`."""

    async def fetch(session, ctx, rows):
        from app.repository.basic.search import revinclude_basics_via_column

        return await revinclude_basics_via_column(prefix, resource_type, key)(
            session, ctx, rows
        )

    return tuple(
        IncludeTarget("Basic", param, resource_type, fetch, reverse=True)
        for param in params
    )
