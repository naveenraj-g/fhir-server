"""`_revinclude=ResearchStudy:...` declarations for the registries of the resources a
ResearchStudy points at (`sponsor`: Organization; `principalinvestigator`: Practitioner and
PractitionerRole; `protocol`: PlanDefinition; `site`: Location).

Kept in one neutral module that imports the ResearchStudy registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def research_study_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """ResearchStudy:<param> - research studies whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.research_study.search import (
                revinclude_research_studies,
            )

            return await revinclude_research_studies(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "ResearchStudy", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
