"""AdverseEventModel row -> FHIR R4 AdverseEvent. The only
read-side mapper.

The resource is stored whole in AdverseEventModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.adverse_event import AdverseEventModel


def to_fhir_adverse_event(adverse_event: AdverseEventModel) -> dict:
    return content_resource(
        "AdverseEvent",
        adverse_event.adverse_event_id,
        adverse_event,
    )
