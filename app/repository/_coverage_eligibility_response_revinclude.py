"""`_revinclude=CoverageEligibilityResponse:...` declarations for the registries of the resources
such a response points at (`patient`: Patient; `request`: CoverageEligibilityRequest;
`requestor`: Practitioner, PractitionerRole, Organization; `insurer`: Organization).

Kept in one neutral module that imports the resource's registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def coverage_eligibility_response_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """CoverageEligibilityResponse:<param> - responses whose `param` names one of the matched rows
    of `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.coverage_eligibility_response.search import (
                revinclude_responses,
            )

            return await revinclude_responses(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "CoverageEligibilityResponse",
            param,
            resource_type,
            fetcher(param),
            reverse=True,
        )
        for param in params
    )
