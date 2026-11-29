"""CompositionModel row -> FHIR R4 Composition. The only
read-side mapper.

The resource is stored whole in CompositionModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.composition import CompositionModel


def to_fhir_composition(composition: CompositionModel) -> dict:
    return content_resource("Composition", composition.composition_id, composition)
