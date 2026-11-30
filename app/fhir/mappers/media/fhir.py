"""MediaModel row -> FHIR R4 Media. The only
read-side mapper.

The resource is stored whole in MediaModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.media import MediaModel


def to_fhir_media(media: MediaModel) -> dict:
    return content_resource("Media", media.media_id, media)
