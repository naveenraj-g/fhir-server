"""`_revinclude=OrganizationAffiliation:...` declarations for the registries of the resources an
OrganizationAffiliation points at (`primary-organization`, `participating-organization` and
`network`: Organization; `location`: Location; `service`: HealthcareService; `endpoint`:
Endpoint).

Kept in one neutral module that imports the OrganizationAffiliation registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def organization_affiliation_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """OrganizationAffiliation:<param> - organization affiliations whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.organization_affiliation.search import (
                revinclude_organization_affiliations,
            )

            return await revinclude_organization_affiliations(
                param, resource_type, key
            )(session, ctx, rows)

        return fetch

    return tuple(
        IncludeTarget(
            "OrganizationAffiliation",
            param,
            resource_type,
            fetcher(param),
            reverse=True,
        )
        for param in params
    )
