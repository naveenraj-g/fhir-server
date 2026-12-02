"""BasicModel row -> FHIR R4 Basic. The only
read-side mapper.

The resource is stored whole in BasicModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.basic import BasicModel


def to_fhir_basic(basic: BasicModel) -> dict:
    return content_resource(
        "Basic",
        basic.basic_id,
        basic,
    )
