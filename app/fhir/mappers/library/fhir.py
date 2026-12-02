"""LibraryModel row -> FHIR R4 Library. The only
read-side mapper.

The resource is stored whole in LibraryModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.library import LibraryModel


def to_fhir_library(library: LibraryModel) -> dict:
    return content_resource(
        "Library",
        library.library_id,
        library,
    )
