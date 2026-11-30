"""InsurancePlanModel row -> FHIR R4 InsurancePlan. The only
read-side mapper.

The resource is stored whole in InsurancePlanModel.content (see the
model's docstring), so this doesn't rebuild anything from columns — see
app.fhir.mappers.content.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.fhir.mappers.content import content_resource

if TYPE_CHECKING:
    from app.models.insurance_plan import InsurancePlanModel


def to_fhir_insurance_plan(insurance_plan: InsurancePlanModel) -> dict:
    return content_resource(
        "InsurancePlan", insurance_plan.insurance_plan_id, insurance_plan
    )
