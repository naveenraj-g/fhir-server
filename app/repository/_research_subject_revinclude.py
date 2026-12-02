"""`_revinclude=ResearchSubject:...` declarations for the registries of the resources a
ResearchSubject points at (`individual` and `patient`: Patient; `study`: ResearchStudy).

Kept in one neutral module that imports the ResearchSubject registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def research_subject_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """ResearchSubject:<param> - research subjects whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.research_subject.search import (
                revinclude_research_subjects,
            )

            return await revinclude_research_subjects(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "ResearchSubject", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
