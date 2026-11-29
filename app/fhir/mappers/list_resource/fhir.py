"""ListModel row -> FHIR R4 List. The only
read-side mapper.

The resource is stored whole in ListModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.list_resource import ListModel


def to_fhir_list_resource(list_resource: ListModel) -> dict:
    return content_resource("List", list_resource.list_resource_id, list_resource)
