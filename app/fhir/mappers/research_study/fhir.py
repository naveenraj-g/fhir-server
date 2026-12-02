"""ResearchStudyModel row -> FHIR R4 ResearchStudy. The only
read-side mapper.

The resource is stored whole in ResearchStudyModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.research_study import ResearchStudyModel


def to_fhir_research_study(research_study: ResearchStudyModel) -> dict:
    return content_resource(
        "ResearchStudy",
        research_study.research_study_id,
        research_study,
    )
