"""DocumentManifestModel row -> FHIR R4 DocumentManifest. The only
read-side mapper.

The resource is stored whole in DocumentManifestModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.document_manifest import DocumentManifestModel


def to_fhir_document_manifest(document_manifest: DocumentManifestModel) -> dict:
    return content_resource(
        "DocumentManifest",
        document_manifest.document_manifest_id,
        document_manifest,
    )
