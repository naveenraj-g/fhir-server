"""`_revinclude=Claim:...` declarations for the registries of the resources a Claim points at
(`patient`: Patient; `enterer`, `provider`, `care-team`, `payee`: the people and organizations;
`insurer`: Organization; `facility`: Location; `encounter`: Encounter; the `*-udi` parameters:
Device).

Kept in one neutral module that imports the Claim registry lazily, so the registries do not
import each other at load (same arrangement as `_flag_revinclude`)."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def claim_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """Claim:<param> - claims whose `param` names one of the matched rows of `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.claim.search import revinclude_claims

            return await revinclude_claims(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget("Claim", param, resource_type, fetcher(param), reverse=True)
        for param in params
    )
