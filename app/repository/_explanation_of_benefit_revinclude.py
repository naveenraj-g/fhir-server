"""`_revinclude=ExplanationOfBenefit:...` declarations for the registries of the resources an
explanation of benefit points at (`patient`, `claim`, `coverage`, `payee`, `enterer`,
`provider`, `care-team`, `facility`, `encounter` and the four `*-udi` Devices).

Kept in one neutral module that imports the resource's registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def explanation_of_benefit_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """ExplanationOfBenefit:<param> - explanations of benefit whose `param` names one of the matched rows
    of `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.explanation_of_benefit.search import (
                revinclude_explanation_of_benefits,
            )

            return await revinclude_explanation_of_benefits(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "ExplanationOfBenefit",
            param,
            resource_type,
            fetcher(param),
            reverse=True,
        )
        for param in params
    )
