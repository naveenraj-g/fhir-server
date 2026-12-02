"""ResearchSubjectModel row -> FHIR R4 ResearchSubject. The only
read-side mapper.

The resource is stored whole in ResearchSubjectModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.research_subject import ResearchSubjectModel


def to_fhir_research_subject(research_subject: ResearchSubjectModel) -> dict:
    return content_resource(
        "ResearchSubject",
        research_subject.research_subject_id,
        research_subject,
    )
