"""DeviceDefinitionModel row -> FHIR R4 DeviceDefinition. The only
read-side mapper.

The resource is stored whole in DeviceDefinitionModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.device_definition import DeviceDefinitionModel


def to_fhir_device_definition(device_definition: DeviceDefinitionModel) -> dict:
    return content_resource(
        "DeviceDefinition",
        device_definition.device_definition_id,
        device_definition,
    )
