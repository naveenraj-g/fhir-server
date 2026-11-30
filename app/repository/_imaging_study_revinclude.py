"""`_revinclude=ImagingStudy:...` declarations for the registries of the resources an imaging
study points at (`subject` / `patient`, `encounter`, `referrer`, `interpreter`, `performer`,
`endpoint`, `basedon`).

Kept in one neutral module that imports the ImagingStudy registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def imaging_study_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """ImagingStudy:<param> - imaging studies whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.imaging_study.search import revinclude_imaging_studies

            return await revinclude_imaging_studies(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "ImagingStudy", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
