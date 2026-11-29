"""DeviceModel row -> FHIR R4 Device. The only
read-side mapper.

The resource is stored whole in DeviceModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.device import DeviceModel


def to_fhir_device(device: DeviceModel) -> dict:
    return content_resource("Device", device.device_id, device)
