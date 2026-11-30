"""`_revinclude=PaymentNotice:...` declarations for the registries of the resources a payment
notice usually points at (`provider`: Practitioner, PractitionerRole, Organization; `request`:
Claim; `response`: ClaimResponse).

Kept in one neutral module that imports the resource's registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def payment_notice_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """PaymentNotice:<param> - payment notices whose `param` names one of the matched rows
    of `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.payment_notice.search import (
                revinclude_payment_notices,
            )

            return await revinclude_payment_notices(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget(
            "PaymentNotice",
            param,
            resource_type,
            fetcher(param),
            reverse=True,
        )
        for param in params
    )
