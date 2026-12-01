"""BodyStructureModel row -> FHIR R4 BodyStructure. The only
read-side mapper.

The resource is stored whole in BodyStructureModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.body_structure import BodyStructureModel


def to_fhir_body_structure(body_structure: BodyStructureModel) -> dict:
    return content_resource(
        "BodyStructure",
        body_structure.body_structure_id,
        body_structure,
    )
