"""ExplanationOfBenefitModel row -> FHIR R4 ExplanationOfBenefit. The only
read-side mapper.

The resource is stored whole in ExplanationOfBenefitModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.explanation_of_benefit import ExplanationOfBenefitModel


def to_fhir_explanation_of_benefit(
    explanation_of_benefit: ExplanationOfBenefitModel,
) -> dict:
    return content_resource(
        "ExplanationOfBenefit",
        explanation_of_benefit.explanation_of_benefit_id,
        explanation_of_benefit,
    )
