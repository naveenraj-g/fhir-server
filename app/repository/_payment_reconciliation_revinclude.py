"""`_revinclude=PaymentReconciliation:...` declarations for the registries of the resources a
reconciliation points at (`payment-issuer`: Organization; `request`: Task; `requestor`:
Practitioner, PractitionerRole, Organization).

Kept in one neutral module that imports the resource's registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def payment_reconciliation_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """PaymentReconciliation:<param> - reconciliations whose `param` names one of the matched rows
    of `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.payment_reconciliation.search import (
                revinclude_reconciliations,
            )

            return await revinclude_reconciliations(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "PaymentReconciliation",
            param,
            resource_type,
            fetcher(param),
            reverse=True,
        )
        for param in params
    )
