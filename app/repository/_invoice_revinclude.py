"""`_revinclude=Invoice:...` declarations for the registries of the resources an Invoice
points at (`subject` / `patient`, `recipient`, `issuer`, `account`, `participant`).

Kept in one neutral module that imports the Invoice registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def invoice_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """Invoice:<param> - invoices whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.invoice.search import revinclude_invoices

            return await revinclude_invoices(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget("Invoice", param, resource_type, fetcher(param), reverse=True)
        for param in params
    )
