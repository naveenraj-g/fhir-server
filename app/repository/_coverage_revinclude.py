"""`_revinclude=Coverage:...` declarations for the registries of the resources a Coverage points
at (`beneficiary` / `patient`: Patient; `subscriber`: Patient, RelatedPerson; `policy-holder` and
`payor`: Patient, RelatedPerson, Organization).

Kept in one neutral module that imports the Coverage registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def coverage_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """Coverage:<param> - coverages whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.coverage.search import revinclude_coverages

            return await revinclude_coverages(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget("Coverage", param, resource_type, fetcher(param), reverse=True)
        for param in params
    )
