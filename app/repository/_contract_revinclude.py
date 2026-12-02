"""`_revinclude=Contract:...` declarations for the registries of the resources a Contract
points at (`subject` / `patient`: Patient; `authority`: Organization; `domain`: Location;
`signer`: Practitioner, PractitionerRole, Organization, Patient, RelatedPerson).

Kept in one neutral module that imports the Contract registry lazily, so the registries do not
import each other at load (same arrangement as `_document_manifest_revinclude`). `subject` is
Reference(Any); it is declared on Patient only."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def reference_contract_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """Contract:<param> - contracts with a reference row of that parameter pointing at one of
    the matched rows of `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.contract.search import (
                revinclude_contracts_via_reference,
            )

            return await revinclude_contracts_via_reference(param, resource_type, key)(
                session, ctx, rows
            )

        return fetch

    return tuple(
        IncludeTarget("Contract", param, resource_type, fetcher(param), reverse=True)
        for param in params
    )
