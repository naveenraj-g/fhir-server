"""DeviceRequestModel row -> FHIR R4 DeviceRequest. The only
read-side mapper.

The resource is stored whole in DeviceRequestModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.device_request import DeviceRequestModel


def to_fhir_device_request(device_request: DeviceRequestModel) -> dict:
    return content_resource(
        "DeviceRequest", device_request.device_request_id, device_request
    )
