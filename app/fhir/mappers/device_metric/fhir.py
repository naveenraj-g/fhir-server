"""DeviceMetricModel row -> FHIR R4 DeviceMetric. The only
read-side mapper.

The resource is stored whole in DeviceMetricModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.device_metric import DeviceMetricModel


def to_fhir_device_metric(device_metric: DeviceMetricModel) -> dict:
    return content_resource(
        "DeviceMetric",
        device_metric.device_metric_id,
        device_metric,
    )
