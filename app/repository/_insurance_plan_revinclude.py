"""`_revinclude=InsurancePlan:...` declarations for the registries of the resources an
insurance plan points at (`owned-by`, `administered-by`: Organization; `endpoint`: Endpoint).

Kept in one neutral module that imports the resource's registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def insurance_plan_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """InsurancePlan:<param> - insurance plans whose `param` names one of the matched rows
    of `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.insurance_plan.search import (
                revinclude_insurance_plans,
            )

            return await revinclude_insurance_plans(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "InsurancePlan",
            param,
            resource_type,
            fetcher(param),
            reverse=True,
        )
        for param in params
    )
