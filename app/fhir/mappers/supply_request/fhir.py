"""SupplyRequestModel row -> FHIR R4 SupplyRequest. The only
read-side mapper.

The resource is stored whole in SupplyRequestModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.supply_request import SupplyRequestModel


def to_fhir_supply_request(supply_request: SupplyRequestModel) -> dict:
    return content_resource(
        "SupplyRequest",
        supply_request.supply_request_id,
        supply_request,
    )
