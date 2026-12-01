"""`_revinclude=Person:...` declarations for the registries of the resources a Person points at
(`link`: Patient, Practitioner, RelatedPerson and Person itself, each also through its own
`patient` / `practitioner` / `relatedperson` parameter; `organization`: Organization).

Kept in one neutral module that imports the Person registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def person_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """Person:<param> - persons whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.person.search import revinclude_persons

            return await revinclude_persons(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget("Person", param, resource_type, fetcher(param), reverse=True)
        for param in params
    )
