"""`_revinclude=DocumentManifest:...` declarations for the registries of the resources a
DocumentManifest points at (`subject` / `patient`: Patient, Practitioner, Group, Device;
`author`: Practitioner, PractitionerRole, Organization, Device, Patient, RelatedPerson;
`recipient`: Patient, Practitioner, PractitionerRole, RelatedPerson, Organization).

Kept in one neutral module that imports the DocumentManifest registry lazily, so the registries
do not import each other at load (same arrangement as `_composition_revinclude`). `item` and
`related-ref` are Reference(Any): there is no reverse include for them."""

from __future__ import annotations

from app.fhir.search import IncludeTarget


def column_document_manifest_revincludes(
    params: tuple[str, ...], prefix: str, resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """DocumentManifest:<param> - manifests whose `prefix` column reference (`subject`) points
    at one of the matched rows of `resource_type`."""

    async def fetch(session, ctx, rows):
        from app.repository.document_manifest.search import (
            revinclude_document_manifests_via_column,
        )

        return await revinclude_document_manifests_via_column(
            prefix, resource_type, key
        )(session, ctx, rows)

    return tuple(
        IncludeTarget("DocumentManifest", param, resource_type, fetch, reverse=True)
        for param in params
    )


def reference_document_manifest_revincludes(
    params: tuple[str, ...], resource_type: str, key
) -> tuple[IncludeTarget, ...]:
    """DocumentManifest:author / :recipient - manifests with a reference row of that parameter
    pointing at one of the matched rows of `resource_type`."""

    def fetcher(param: str):
        async def fetch(session, ctx, rows):
            from app.repository.document_manifest.search import (
                revinclude_document_manifests_via_reference,
            )

            return await revinclude_document_manifests_via_reference(
                param, resource_type, key
            )(session, ctx, rows)

        return fetch

    return tuple(
        IncludeTarget(
            "DocumentManifest", param, resource_type, fetcher(param), reverse=True
        )
        for param in params
    )
