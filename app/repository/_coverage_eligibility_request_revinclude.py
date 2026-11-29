"""`_revinclude=CoverageEligibilityRequest:...` declarations for the registries of the resources
such a request points at (`patient`: Patient; `enterer`: Practitioner, PractitionerRole;
`provider`: also Organization; `facility`: Location).

Kept in one neutral module that imports the resource's registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def coverage_eligibility_request_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """CoverageEligibilityRequest:<param> - requests whose `param` names one of the matched rows
    of `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.coverage_eligibility_request.search import (
                revinclude_requests,
            )

            return await revinclude_requests(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "CoverageEligibilityRequest",
            param,
            resource_type,
            fetcher(param),
            reverse=True,
        )
        for param in params
    )
