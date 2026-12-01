"""RequestGroupModel row -> FHIR R4 RequestGroup. The only
read-side mapper.

The resource is stored whole in RequestGroupModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.request_group import RequestGroupModel


def to_fhir_request_group(request_group: RequestGroupModel) -> dict:
    return content_resource(
        "RequestGroup",
        request_group.request_group_id,
        request_group,
    )
