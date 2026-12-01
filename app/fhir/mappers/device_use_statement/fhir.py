"""DeviceUseStatementModel row -> FHIR R4 DeviceUseStatement. The only
read-side mapper.

The resource is stored whole in DeviceUseStatementModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.device_use_statement import DeviceUseStatementModel


def to_fhir_device_use_statement(device_use_statement: DeviceUseStatementModel) -> dict:
    return content_resource(
        "DeviceUseStatement",
        device_use_statement.device_use_statement_id,
        device_use_statement,
    )
