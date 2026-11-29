"""AuditEventModel row -> FHIR R4 AuditEvent. The only
read-side mapper.

The resource is stored whole in AuditEventModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.audit_event import AuditEventModel


def to_fhir_audit_event(audit_event: AuditEventModel) -> dict:
    return content_resource("AuditEvent", audit_event.audit_event_id, audit_event)
