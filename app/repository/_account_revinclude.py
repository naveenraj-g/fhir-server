"""`_revinclude=Account:...` declarations for the registries of the resources an Account points
at (`subject`: seven types; `patient`: Patient; `owner`: Organization).

Kept in one neutral module that imports the Account registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def account_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """Account:<param> - accounts whose `param` names one of the matched rows of
    `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.account.search import revinclude_accounts

            return await revinclude_accounts(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget("Account", param, resource_type, fetcher(param), reverse=True)
        for param in params
    )
