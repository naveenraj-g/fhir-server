"""`_revinclude=VisionPrescription:...` declarations for the registries of the resources a
VisionPrescription points at (`patient`, `encounter`, `prescriber`).

Kept in one neutral module that imports the VisionPrescription registry lazily, so the registries do
not import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def vision_prescription_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """VisionPrescription:<param> - vision prescriptions whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.vision_prescription.search import (
                revinclude_vision_prescriptions,
            )

            return await revinclude_vision_prescriptions(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "VisionPrescription", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
