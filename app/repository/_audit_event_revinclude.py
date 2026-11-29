"""`_revinclude=AuditEvent:...` declarations for the registries of the resources an AuditEvent
names as an agent or as its source (and `AuditEvent:patient` on Patient).

Kept in one neutral module that imports the AuditEvent registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def audit_event_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """AuditEvent:<param> - audit events whose `param` (`agent`, `source`, `patient`) names one
    of the matched rows of `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.audit_event.search import revinclude_audit_events

            return await revinclude_audit_events(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget("AuditEvent", param, resource_type, fetcher(param), reverse=True)
        for param in params
    )
