"""MessageHeaderModel row -> FHIR R4 MessageHeader. The only
read-side mapper.

The resource is stored whole in MessageHeaderModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.message_header import MessageHeaderModel


def to_fhir_message_header(message_header: MessageHeaderModel) -> dict:
    return content_resource(
        "MessageHeader",
        message_header.message_header_id,
        message_header,
    )
